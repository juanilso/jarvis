"""📋 Resumo da Juliana: em vez de uma mensagem no Telegram para cada evento do atendimento e dos pagamentos, os
eventos vão para uma fila e saem juntos, num resumo.

- tipo "ok"      → resolvido sozinho (renovou, avisou o cliente…): só entra no resumo periódico;
- tipo "info"    → para você saber (aguardando pagamento, comprovante conferido…): resumo periódico;
- tipo "precisa" → precisa de você (cliente esperando): adianta o resumo (sai em até `urgente_min` minutos,
                   juntando o que mais acontecer nesse tempo).
Intervalo (painel → Painel do IPTV → “Resumo da Juliana”): `resumo_min` (padrão 180 min; 0 = desligado: manda na
hora, como antes). Na madrugada (0h–7h) só sai o que precisa de você. /resumo no Telegram manda o resumo na hora.
Vários processos (web e Telegram) escrevem na mesma fila: trava de arquivo (fcntl) evita resumo duplicado.
"""
import fcntl
import json
import os
import threading
import time

import jarvis_core as core

ARQ = os.path.join(core.CONFIG_DIR, "atendimento", "resumo.json")
ICONE = {"ok": "✅", "info": "ℹ️", "precisa": "⚠️"}


def _cfg():
    try:
        import painel_api
        c = painel_api.config()
        return max(0, int(str(c.get("resumo_min", "180")) or 0)), max(1, int(str(c.get("urgente_min", "15")) or 15))
    except Exception:  # noqa: BLE001
        return 180, 15


class _Trava:
    def __enter__(self):
        os.makedirs(os.path.dirname(ARQ), exist_ok=True)
        self.f = open(ARQ + ".lock", "a")
        fcntl.flock(self.f, fcntl.LOCK_EX)
        return self

    def __exit__(self, *a):
        fcntl.flock(self.f, fcntl.LOCK_UN)
        self.f.close()


def _ler():
    try:
        return json.load(open(ARQ, encoding="utf-8"))
    except (OSError, ValueError):
        return {"eventos": [], "ultimo": time.time()}


def _salvar(d):
    tmp = ARQ + ".tmp"
    json.dump(d, open(tmp, "w", encoding="utf-8"), ensure_ascii=False)
    os.replace(tmp, ARQ)


def registrar(texto, tipo="info", chave=None):
    """Guarda um evento para o próximo resumo. chave: evita repetir o mesmo assunto (o mais novo substitui)."""
    intervalo, _ = _cfg()
    if intervalo == 0:  # resumo desligado: comportamento antigo (manda na hora)
        import rotinas
        return rotinas.avisar_telegram(f"{ICONE.get(tipo, '•')} {texto}")
    with _Trava():
        d = _ler()
        if chave:
            d["eventos"] = [e for e in d["eventos"] if e.get("chave") != chave]
        d["eventos"].append({"t": time.time(), "tipo": tipo, "x": str(texto)[:700], "chave": chave})
        d["eventos"] = d["eventos"][-400:]
        _salvar(d)
    enviar_se_hora()
    return True


def texto_resumo(eventos):
    if not eventos:
        return ""
    grupos = [("precisa", "⚠️ Precisa de você"), ("info", "ℹ️ Para você saber"), ("ok", "✅ Resolvido pela Juliana")]
    partes = [f"📋 Resumo do atendimento ({time.strftime('%d/%m %H:%M')}) — {len(eventos)} evento(s)"]
    for tipo, titulo in grupos:
        itens = [e for e in eventos if e["tipo"] == tipo]
        if not itens:
            continue
        partes.append(f"\n{titulo} ({len(itens)}):")
        mostrar = itens if tipo != "ok" or len(itens) <= 25 else itens[-25:]
        for e in mostrar:
            partes.append(f"• {time.strftime('%H:%M', time.localtime(e['t']))} {e['x']}")
        if len(mostrar) < len(itens):
            partes.append(f"• … e mais {len(itens) - len(mostrar)} (veja 📋 Status no painel)")
    return "\n".join(partes)


def enviar_se_hora(forcar=False, mandar=True):
    """Manda o resumo se já deu o intervalo (ou se há algo que precisa de você há `urgente_min`)."""
    intervalo, urgente = _cfg()
    agora = time.time()
    with _Trava():
        d = _ler()
        ev = d.get("eventos", [])
        if not ev:
            if forcar:
                d["ultimo"] = agora
                _salvar(d)
            return "Nada novo desde o último resumo. ✅" if forcar else None
        hora = time.localtime(agora).tm_hour
        precisa = [e for e in ev if e["tipo"] == "precisa"]
        madrugada = hora < 7
        if not forcar:
            vence_intervalo = intervalo and agora - d.get("ultimo", 0) >= intervalo * 60 and not madrugada
            vence_urgente = precisa and agora - min(e["t"] for e in precisa) >= urgente * 60
            if not (vence_intervalo or vence_urgente):
                return None
        if madrugada and not forcar:  # de madrugada: só o que precisa de você; o resto fica para de manhã
            enviar, fica = precisa, [e for e in ev if e["tipo"] != "precisa"]
        else:
            enviar, fica = ev, []
        d["eventos"], d["ultimo"] = fica, (agora if not fica else d.get("ultimo", agora))
        _salvar(d)
    texto = texto_resumo(enviar)
    if not mandar:
        return texto
    import rotinas
    rotinas.avisar_telegram(texto)
    try:  # a Juliana também fala com você no WhatsApp: lá vai o mesmo resumo (nunca um por evento)
        import atendimento
        if atendimento._agente_do_dono() == "juliana":
            atendimento.mandar_ao_dono(texto, aviso=True)
    except Exception:  # noqa: BLE001
        pass
    return texto


def _laco():
    while True:
        time.sleep(300)
        try:
            import pagamentos
            pagamentos.comprovantes_sem_fastflow()
        except Exception as e:  # noqa: BLE001
            print("resumo: conciliação de comprovantes:", e, flush=True)
        try:
            enviar_se_hora()
        except Exception as e:  # noqa: BLE001
            print("resumo do atendimento:", e, flush=True)


_iniciado = {"ok": False}


def iniciar():
    """Chamado pelos processos que atendem (web e Telegram); a trava de arquivo evita resumo em dobro."""
    if not _iniciado["ok"]:
        _iniciado["ok"] = True
        threading.Thread(target=_laco, daemon=True).start()
