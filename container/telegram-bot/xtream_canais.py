"""📺 Teste de canais do Xtream UI: testa as FONTES de um canal (o link de origem entrega vídeo/áudio?) e a SAÍDA
(o canal chega ao cliente pela linha de teste?), diz o diagnóstico e sugere/faz o ajuste.

- `testar(canal)`: estado no painel + cada fonte com ffprobe rodando NO SERVIDOR (de onde o Xtream puxa a fonte) +
  a saída pela linha de teste (se configurada). Diagnóstico e sugestão:
    fonte atual fora e outra fonte ok  → trocar para a fonte boa (coloca em 1º) e reiniciar;
    todas as fontes fora               → a origem caiu: trocar a fonte (nova) ou falar com o fornecedor;
    fontes ok mas canal caído/sem saída → reiniciar o canal;
    tudo ok                             → canal ok (o problema é do aparelho/internet do cliente).
- `amostra(n)`: rotina por amostragem (1.300 canais não dá para testar todos): primeiro os que clientes reclamaram,
  depois os caídos/iniciando, os mais assistidos agora e um sorteio do resto.
- Ações (`acao`): reiniciar (derruba o processo do canal; o monitor do Xtream sobe de novo — só no servidor que o
  Jarvis acessa por SSH) e trocar a fonte (reordena as fontes do canal, com backup da linha). Pedido pelo Jarvis =
  PROPOSTA que o dono aprova (🗄); clique do dono no painel (com senha) = executa na hora.
"""
import json
import os
import random
import re
import shlex
import time

import jarvis_core as core

HIST = os.path.join(core.CONFIG_DIR, "jarvis-xtream-testes.json")
URL_OK = re.compile(r"^(https?|rtmp|rtmps|rtsp|udp|rtp|srt|mmsh?)://[^\s'\"`$;|&<>]+$", re.I)


class Erro(Exception):
    pass


def _x():
    import xtream
    return xtream


def _sql(q):
    return _x()._sql(q)


def _srv():
    import servidores
    nome = _x().config().get("servidor")
    if not nome:
        raise Erro("o servidor do Xtream UI não está escolhido (painel → 📡 Xtream UI)")
    return servidores.servidor(nome)


def _canal(ref):
    """Aceita o ID ou o nome (usa a busca do Xtream)."""
    ref = str(ref or "").strip()
    if ref.isdigit():
        return int(ref)
    achados = _x().buscar_canal(ref)
    if not achados:
        raise Erro(f"não achei canal parecido com “{ref}”")
    return int(achados[0]["id"])


def dados(stream_id):
    q = ("SELECT s.id, s.stream_display_name AS nome, s.stream_source, ss.server_id, ss.pid, ss.monitor_pid, "
         "ss.stream_status, ss.on_demand, ss.stream_started, ss.current_source, ss.bitrate "
         f"FROM streams s LEFT JOIN streams_sys ss ON ss.stream_id = s.id WHERE s.id = {int(stream_id)}")
    try:
        rs = _sql(q)
    except Exception:  # noqa: BLE001  (versões sem current_source/bitrate)
        rs = _sql(q.replace(", ss.current_source, ss.bitrate", ""))
    if not rs:
        raise Erro(f"canal {stream_id} não existe")
    try:
        fontes = [f for f in json.loads(rs[0].get("stream_source") or "[]") if isinstance(f, str)]
    except ValueError:
        fontes = []
    servs = {str(r["id"]): r for r in _sql("SELECT id, server_name, server_ip, http_broadcast_port FROM streaming_servers")}
    return {"id": int(rs[0]["id"]), "nome": rs[0]["nome"], "fontes": fontes, "linhas_sys": rs, "servidores": servs}


def _probe_remoto(urls, timeout=20):
    """ffprobe de cada URL, rodando no servidor do Xtream (só leitura). Devolve [{ok, ms, video, audio, erro}]."""
    import servidores
    s = _srv()
    partes = ['F="$(command -v ffprobe || ls /home/xtreamcodes/iptv_xtream_codes/bin/ffprobe 2>/dev/null)"',
              '[ -z "$F" ] && { echo "SEM_FFPROBE"; exit 0; }']
    for i, u in enumerate(urls):
        partes.append(f'echo "@@{i}"; T0=$(date +%s%N); timeout {timeout} "$F" -v error -rw_timeout 10000000 '
                      f'-analyzeduration 5000000 -probesize 5000000 -show_entries stream=codec_type,codec_name,width,height '
                      f'-of compact=p=0:nk=0 -i {shlex.quote(u)} 2>&1 | head -n 8; echo "@@FIM $? $(( ($(date +%s%N)-T0)/1000000 ))"')
    code, saida = servidores._rodar(s, ["ssh"] + servidores._opcoes(s) + [f"{s['usuario']}@{s['host']}", "bash -s"],
                                    timeout * len(urls) + 40, entrada="\n".join(partes) + "\n")
    if "SEM_FFPROBE" in saida:
        raise Erro("o servidor não tem ffprobe (nem o do Xtream em /home/xtreamcodes/iptv_xtream_codes/bin)")
    res = []
    for i in range(len(urls)):
        bloco = saida.split(f"@@{i}\n", 1)[1].split("@@FIM", 1) if f"@@{i}\n" in saida else ["", " 1 0"]
        corpo, fim = bloco[0], (bloco[1].split("\n")[0] if len(bloco) > 1 else " 1 0")
        ms = int((fim.split() + ["0", "0"])[1]) if fim.split() else 0
        video = re.search(r"codec_name=(\w+)\|codec_type=video(?:\|width=(\d+)\|height=(\d+))?", corpo) or \
            re.search(r"codec_name=(\w+)[^\n]*codec_type=video[^\n]*?(?:width=(\d+)\|height=(\d+))?", corpo)
        audio = re.search(r"codec_name=(\w+)[^\n]*codec_type=audio", corpo)
        ok = bool(video or audio)
        erro = "" if ok else (re.sub(r"\s+", " ", corpo).strip()[-160:] or ("tempo esgotado" if ms >= timeout * 1000 else "sem resposta"))
        res.append({"ok": ok, "ms": ms, "video": (f"{video.group(1)} {video.group(2)}x{video.group(3)}" if video and video.group(2)
                                                   else video.group(1) if video else ""),
                    "audio": audio.group(1) if audio else "", "erro": erro})
    return res


def _url_saida(d):
    """Endereço do canal como um cliente vê (pela linha de teste configurada), a partir do próprio servidor."""
    lt = _x().config().get("linha_teste") or {}
    if not (lt.get("usuario") and lt.get("senha")):
        return None
    porta = next((r.get("http_broadcast_port") for r in d["servidores"].values() if r.get("http_broadcast_port")), 25461)
    return f"http://127.0.0.1:{int(porta or 25461)}/live/{lt['usuario']}/{lt['senha']}/{d['id']}.ts"


def testar(ref, saida=True, registrar=True):
    x = _x()
    d = dados(_canal(ref))
    estados = [x.estado_canal(r) for r in d["linhas_sys"] if r.get("server_id") is not None] or ["sem servidor"]
    fontes_ok = [f for f in d["fontes"] if URL_OK.match(f)]
    urls = fontes_ok[:6]
    url_s = _url_saida(d) if saida else None
    resultados = _probe_remoto(urls + ([url_s] if url_s else []))
    rf, rs_ = resultados[:len(urls)], (resultados[len(urls)] if url_s else None)
    atual = None
    for r in d["linhas_sys"]:
        if str(r.get("current_source") or "").strip():
            atual = str(r["current_source"]).strip()
    idx_atual = next((i for i, f in enumerate(urls) if atual and (f == atual or atual in f)), 0 if urls else None)
    no_ar = any(e in ("no_ar", "direto", "sob_demanda") for e in estados)
    boas = [i for i, r in enumerate(rf) if r["ok"]]
    if not urls:
        diag, sug = "o canal não tem fonte cadastrada que eu consiga testar", "conferir as fontes no painel do Xtream"
        acao = None
    elif not boas:
        diag = "TODAS as fontes estão fora (a origem caiu ou bloqueou o servidor)"
        sug, acao = "trocar a fonte por uma nova ou falar com o fornecedor dessa origem", None
    elif idx_atual is not None and idx_atual < len(rf) and not rf[idx_atual]["ok"]:
        diag = f"a fonte em uso (nº {idx_atual + 1}) está fora; a fonte nº {boas[0] + 1} está boa"
        sug, acao = f"trocar para a fonte nº {boas[0] + 1} e reiniciar", {"acao": "fonte", "idx": boas[0]}
    elif not no_ar or (rs_ is not None and not rs_["ok"]):
        diag = ("as fontes estão boas, mas o canal está " + "/".join(x.ESTADOS.get(e, e) for e in estados)
                + ("" if rs_ is None or rs_["ok"] else " e não chega ao cliente pela linha de teste"))
        sug, acao = "reiniciar o canal", {"acao": "reiniciar"}
    else:
        diag, sug, acao = ("tudo ok: fonte boa e canal no ar" + ("" if rs_ is None else " chegando ao cliente"),
                           "se o cliente ainda reclama, é do aparelho/internet dele (ou do app)", None)
    out = {"id": d["id"], "nome": d["nome"], "estado": estados, "fontes": [{"n": i + 1, "url": _mascara(u), **r}
                                                                          for i, (u, r) in enumerate(zip(urls, rf))],
           "em_uso": (idx_atual + 1) if idx_atual is not None else None, "saida": rs_, "diagnostico": diag,
           "sugestao": sug, "acao_sugerida": acao, "t": time.time()}
    if registrar:
        _guardar(out)
    return out


def _mascara(u):
    """Esconde usuário/senha da URL da fonte (aparece no painel e no Telegram)."""
    u = re.sub(r"(://)[^/@\s]+:[^/@\s]+@", r"\1***:***@", u)
    return re.sub(r"(/(?:live|movie|series)/)[^/]+/[^/]+/", r"\1***/***/", u)


def texto(r):
    linhas = [f"📺 {r['nome']} (#{r['id']}) — {', '.join(_x().ESTADOS.get(e, e) for e in r['estado'])}"]
    for f in r["fontes"]:
        linhas.append(f"  fonte {f['n']}{' (em uso)' if r['em_uso'] == f['n'] else ''}: "
                      + (f"✅ {f['video'] or '?'}{' + ' + f['audio'] if f['audio'] else ''} em {f['ms'] / 1000:.1f}s" if f["ok"]
                         else f"❌ {f['erro'][:90]}"))
    if r.get("saida"):
        linhas.append("  saída (como o cliente vê): " + ("✅ chegando" if r["saida"]["ok"] else f"❌ {r['saida']['erro'][:90]}"))
    linhas.append(f"Diagnóstico: {r['diagnostico']}\nSugestão: {r['sugestao']}")
    return "\n".join(linhas)


def _guardar(r):
    try:
        h = json.load(open(HIST, encoding="utf-8"))
    except (OSError, ValueError):
        h = {}
    h[str(r["id"])] = r
    h = dict(sorted(h.items(), key=lambda kv: kv[1]["t"])[-2000:])
    tmp = HIST + ".tmp"
    json.dump(h, open(tmp, "w", encoding="utf-8"), ensure_ascii=False)
    os.replace(tmp, HIST)


def historico(n=200):
    try:
        h = json.load(open(HIST, encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return sorted(h.values(), key=lambda r: (r["acao_sugerida"] is None and "TODAS" not in r["diagnostico"], -r["t"]))[:n]


def amostra(n=20):
    """Escolhe e testa n canais: reclamados → com problema → mais assistidos → sorteio."""
    x = _x()
    sit = x.situacao(max_idade=0)
    canais = {}
    for c in sit["canais"].values():
        canais.setdefault(c["id"], c)
    escolhidos = []
    try:  # canais que clientes reclamaram nas últimas 24 h (mais reclamados primeiro)
        cont = {}
        with open(x.RECLAMACOES, encoding="utf-8") as f:
            for ln in f.readlines()[-3000:]:
                try:
                    r = json.loads(ln)
                except ValueError:
                    continue
                if r.get("t", 0) > time.time() - 86400 and str(r.get("canal") or "").isdigit():
                    cont[int(r["canal"])] = cont.get(int(r["canal"]), 0) + 1
        escolhidos += [cid for cid, _ in sorted(cont.items(), key=lambda kv: -kv[1]) if cid in canais]
    except OSError:
        pass
    ign = set(x.config().get("ignorar") or [])
    ruins = [c["id"] for c in canais.values() if c["estado"] in ("caido", "iniciando") and c["id"] not in ign]
    vistos = sorted(canais.values(), key=lambda c: -c.get("assistindo", 0))
    for cid in ruins + [c["id"] for c in vistos[:max(3, n // 3)] if c.get("assistindo")]:
        if cid not in escolhidos:
            escolhidos.append(cid)
    resto = [cid for cid in canais if cid not in escolhidos and cid not in ign]
    random.shuffle(resto)
    escolhidos = (escolhidos + resto)[:n]
    res, problemas = [], []
    for cid in escolhidos:
        try:
            r = testar(cid, saida=True)
        except Exception as e:  # noqa: BLE001
            r = {"id": cid, "nome": canais[cid]["nome"], "erro": str(e)[:160]}
        res.append(r)
        if r.get("acao_sugerida") or "TODAS" in r.get("diagnostico", ""):
            problemas.append(r)
    if problemas:
        try:
            import resumo_atend
            for r in problemas:
                resumo_atend.registrar(f"📺 canal {r['nome']} (#{r['id']}): {r['diagnostico']} → {r['sugestao']}",
                                       "precisa", f"canal-{r['id']}")
        except Exception:  # noqa: BLE001
            pass
    if _x().config().get("reiniciar_auto"):
        for r in problemas:
            if (r.get("acao_sugerida") or {}).get("acao") == "reiniciar":
                try:
                    acao(r["id"], "reiniciar", quem="rotina (reinício automático ligado)")
                except Exception as e:  # noqa: BLE001
                    print("reinício automático:", r["id"], e, flush=True)
    return {"testados": len(res), "problemas": len(problemas), "resultados": res}


# ------------------------------------------------------------------ ações
def _no_servidor_do_jarvis(d, linha):
    s = _srv()
    sv = d["servidores"].get(str(linha.get("server_id"))) or {}
    return sv.get("server_ip") in (s["host"], "127.0.0.1", "localhost") or len(d["servidores"]) == 1


def acao(stream_id, qual, idx=None, quem="dono (painel)"):
    """Executa (o dono aprovou ou clicou no painel com senha). qual: reiniciar | fonte (idx = nº da fonte, 0-based)."""
    import servidores
    d = dados(int(stream_id))
    s = _srv()
    feito = []
    if qual == "fonte":
        if idx is None or not 0 <= int(idx) < len(d["fontes"]):
            raise Erro("número da fonte inválido")
        idx = int(idx)
        nova = [d["fontes"][idx]] + [f for i, f in enumerate(d["fontes"]) if i != idx]
        novo_json = json.dumps(nova, ensure_ascii=False)
        if "'" in novo_json or "\\" in novo_json.replace("\\/", ""):
            raise Erro("a fonte tem caracteres que eu não gravo com segurança: troque pelo painel do Xtream")
        antes = json.dumps(d["fontes"], ensure_ascii=False)
        with servidores._Banco(s) as b:
            code, saida = b.rodar(["mysql", "-B", s["db"]["banco"]],
                                  entrada=f"UPDATE streams SET stream_source='{novo_json}' WHERE id={d['id']} LIMIT 1;\n",
                                  timeout=60)
        if code:
            raise Erro("o banco recusou (o usuário do MySQL precisa de UPDATE em streams): " + saida.strip()[-200:])
        with open(os.path.join(core.CONFIG_DIR, "jarvis-xtream-alteracoes.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": time.time(), "id": os.urandom(4).hex(), "login": f"canal {d['nome']} (#{d['id']})",
                                "uid": d["id"], "acao": f"fonte {idx + 1} em 1º", "antes": antes, "depois": novo_json,
                                "quem": quem, "tabela": "streams"}, ensure_ascii=False) + "\n")
        feito.append(f"fonte nº {idx + 1} passou a ser a 1ª")
        qual = "reiniciar"
    if qual == "reiniciar":
        # com vídeo rodando: derruba o ffmpeg do canal (o monitor do Xtream sobe de novo); caído (sem ffmpeg): derruba o
        # monitor do canal (o cron do Xtream recria). Sempre confere no /proc que o processo é DESTE canal.
        alvos = [r for r in d["linhas_sys"] if (int(r.get("pid") or 0) > 0 or int(r.get("monitor_pid") or 0) > 0)
                 and _no_servidor_do_jarvis(d, r)]
        if not alvos:
            feito.append("não reiniciei: o canal não está rodando no servidor que eu acesso (reinicie pelo painel do Xtream)")
        for r in alvos:
            if int(r.get("pid") or 0) > 0:
                pid, teste = int(r["pid"]), f"grep -q '/{d['id']}_'"
            else:
                pid, teste = int(r["monitor_pid"]), f"grep -qiE '(monitor|xtream).*\\b{d['id']}\\b|\\b{d['id']}\\b.*(monitor|xtream)'"
            cmd = (f"if tr '\\0' ' ' < /proc/{pid}/cmdline 2>/dev/null | {teste}; then kill {pid} && echo REINICIADO; "
                   "else echo NAO_E_O_CANAL; fi")
            code, saida = servidores._rodar(s, ["ssh"] + servidores._opcoes(s) + [f"{s['usuario']}@{s['host']}",
                                                                                 cmd if s.get("usuario") == "root" else f"sudo -n bash -c {shlex.quote(cmd)}"], 60)
            feito.append("reiniciado (o monitor do Xtream sobe de novo em segundos)" if "REINICIADO" in saida
                         else "não reiniciei: o processo não é deste canal (pode ter mudado)")
        servidores._auditar(s, "canal-acao", f"{qual} #{d['id']}", True, {"quem": quem})
    try:
        import resumo_atend
        resumo_atend.registrar(f"📺 canal {d['nome']} (#{d['id']}): " + "; ".join(feito) + f" ({quem})", "ok")
    except Exception:  # noqa: BLE001
        pass
    return f"📺 {d['nome']} (#{d['id']}): " + "; ".join(feito)


def propor(stream_id, qual, idx=None, motivo=""):
    """O Jarvis pede → vira proposta no 🗄 (o dono aprova com código)."""
    import banco_mudancas as bm
    import hashlib
    import secrets
    d = dados(int(stream_id))
    params = {"stream_id": d["id"], "qual": qual, "idx": idx}
    rotulo = "reiniciar" if qual == "reiniciar" else f"trocar para a fonte nº {int(idx) + 1} (em 1º) e reiniciar"
    p = {"id": secrets.token_hex(4), "servidor": _x().config()["servidor"], "ambiente": "producao", "tipo": "CANAL",
         "tabela": "streams", "params": params, "motivo": " ".join(str(motivo or rotulo).split())[:300], "linhas": 1,
         "total_tabela": 0, "amostra": [], "sql": f"Canal {d['nome']} (#{d['id']}): {rotulo}", "status": "nova",
         "criada": time.time(), "origem": "jarvis"}
    p["hash"] = hashlib.sha256(json.dumps(params, sort_keys=True).encode()).hexdigest()
    bm._gravar(p)
    return p


def cli(args):
    import argparse
    ap = argparse.ArgumentParser(prog="jarvis-xtream canais")
    ap.add_argument("acao", choices=["testar", "amostra", "historico", "propor"])
    ap.add_argument("alvo", nargs="?")
    ap.add_argument("qual", nargs="?", help="no propor: reiniciar | fonte")
    ap.add_argument("--fonte", type=int, help="nº da fonte (1, 2, …) para colocar em 1º")
    ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--motivo", default="")
    a = ap.parse_args(args)
    try:
        if a.acao == "testar":
            print(texto(testar(a.alvo)))
        elif a.acao == "amostra":
            r = amostra(a.n)
            print(f"Testei {r['testados']} canais, {r['problemas']} com problema:")
            for x in r["resultados"]:
                if x.get("acao_sugerida") or "TODAS" in x.get("diagnostico", "") or x.get("erro"):
                    print(f"• {x['nome']} (#{x['id']}): {x.get('diagnostico') or x.get('erro')} → {x.get('sugestao', '')}")
        elif a.acao == "historico":
            for x in historico(30):
                print(f"• {time.strftime('%d/%m %H:%M', time.localtime(x['t']))} {x['nome']} (#{x['id']}): {x['diagnostico']}")
        else:
            cid = _canal(a.alvo)
            if a.qual not in ("reiniciar", "fonte"):
                print("use: propor <canal> reiniciar | propor <canal> fonte --fonte N")
                return 2
            p = propor(cid, a.qual, (a.fonte - 1) if a.fonte else None, a.motivo)
            print(f"{p['sql']}\nProposta #{p['id']} enviada ao dono (Telegram + 🗄). Executa quando ele aprovar.")
    except Exception as e:  # noqa: BLE001
        print("erro:", e)
        return 1
    return 0
