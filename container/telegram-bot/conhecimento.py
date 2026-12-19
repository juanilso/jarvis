"""📚 O que a Juliana e o auditor sabem do SEU negócio e vão aprendendo.

1. 📱 GUIA DOS APLICATIVOS (você escreve, no painel → 🎬 Materiais da Juliana): como reconhecer cada aplicativo na
   tela, onde fica o login nele e os passos para os problemas comuns (reload, reinstalar…). Vai para quem lê os
   prints (achar o login no lugar certo) e para a Juliana e o auditor.
2. 🧠 LIÇÕES DOS CASOS RESOLVIDOS (automático): quando um caso da auditoria termina com o cliente confirmando que
   resolveu, a IA escreve uma lição curta (situação → o que resolveu). As mais recentes vão para a Juliana e o
   auditor. Você vê e apaga no painel (🕵️ Auditoria → 🧠 Lições).
"""
import json
import os
import re
import threading
import time

import jarvis_core as core

DIR = os.path.join(core.CONFIG_DIR, "atendimento")
GUIA = os.path.join(DIR, "guia_apps.md")
LICOES = os.path.join(DIR, "licoes.json")
MAX_LICOES = 60
_trava = threading.Lock()

EXEMPLO_GUIA = """# Exemplo (apague e escreva o seu)
## App XPTO (TV Box / celular Android)
- Como reconhecer: tela azul com o logo XPTO no alto.
- Onde fica o login: no alto, à esquerda, abaixo do logo (“Usuário: …”).
- Travou / sem sinal: Configurações → Atualizar lista (reload). Se não voltar: fechar e abrir o app, reiniciar o roteador.

## App Tela Grande (TV)
- Onde fica o login: no meio da tela, ao lado da palavra LOGIN.
"""


def guia():
    try:
        return open(GUIA, encoding="utf-8").read().strip()
    except OSError:
        return ""


def salvar_guia(texto):
    os.makedirs(DIR, exist_ok=True)
    texto = str(texto or "").strip()[:12000]
    tmp = GUIA + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(texto + "\n")
    os.replace(tmp, GUIA)
    return texto


def licoes():
    try:
        return json.load(open(LICOES, encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _salvar_licoes(ls):
    os.makedirs(DIR, exist_ok=True)
    tmp = LICOES + ".tmp"
    json.dump(ls[-MAX_LICOES:], open(tmp, "w", encoding="utf-8"), ensure_ascii=False)
    os.replace(tmp, LICOES)


def apagar_licao(lid):
    with _trava:
        ls = [x for x in licoes() if x.get("id") != lid]
        _salvar_licoes(ls)


def nova_licao(texto, origem=""):
    texto = re.sub(r"\s+", " ", str(texto or "")).strip()[:400]
    if len(texto) < 15:
        return None
    with _trava:
        ls = licoes()
        if any(x["x"].lower() == texto.lower() for x in ls):
            return None
        item = {"id": f"L{int(time.time())}{len(ls)}", "x": texto, "t": time.time(), "origem": origem}
        ls.append(item)
        _salvar_licoes(ls)
    return item


def bloco(para="atendimento"):
    """Texto para o prompt da Juliana/auditor: o guia (se houver) e as lições recentes."""
    partes = []
    g = guia()
    if g:
        partes.append("GUIA DOS APLICATIVOS DO DONO (vale mais que o que você acha; use para reconhecer o app, achar o "
                      "login e orientar os passos):\n" + g[:6000])
    ls = licoes()[-15:]
    if ls:
        partes.append("LIÇÕES DE CASOS JÁ RESOLVIDOS (o que funcionou antes; use quando a situação for parecida):\n" +
                      "\n".join(f"- {x['x']}" for x in ls))
    return ("\n\n" + "\n\n".join(partes) + "\n") if partes else ""


def para_imagem():
    """Trecho do guia para quem lê os prints: onde fica o login em cada app."""
    g = guia()
    extra = ""
    try:  # 🧠 o que o cérebro aprendeu olhando os prints que o dono mandou de cada app
        import cerebro_atend
        extra = cerebro_atend.para_imagem()
    except Exception:  # noqa: BLE001
        pass
    return (("\nGUIA DOS APLICATIVOS (onde fica o login em cada um):\n" + g[:3000] + "\n") if g else "") + extra


def aprender_do_caso(caso, historico, chamar_modelo):
    """Caso resolvido com o OK do cliente → uma lição curta (situação → o que resolveu). Em segundo plano."""
    def _rodar():
        try:
            conversa = "\n".join(f"{'Cliente' if m['p'] == 'cliente' else 'Atendimento'}: {m['x'][:250]}" for m in historico[-20:])
            pedido = ("Este atendimento de IPTV terminou com o cliente confirmando que resolveu. Escreva UMA lição curta (até "
                      "2 frases) para o atendimento usar em casos parecidos: “Quando <situação>, <o que resolveu>.” Sem nomes, "
                      "telefones, logins ou valores do cliente. Se não houver nada útil para aprender, responda só: NADA.\n\n"
                      f"Tipo do caso: {caso.get('tipo')} · {str(caso.get('motivo', ''))[:200]}\n\n{conversa}")
            r = chamar_modelo("Você extrai lições curtas de atendimentos.", [{"role": "user", "content": pedido}],
                              max_tokens=160, tempo=90, perfil="paulo").strip()
            if r and not r.upper().startswith("NADA"):
                nova_licao(r.splitlines()[0], origem=caso.get("id", ""))
        except Exception as x:  # noqa: BLE001
            print("conhecimento: lição:", type(x).__name__, str(x)[:120], flush=True)
    threading.Thread(target=_rodar, daemon=True, name="licao").start()
