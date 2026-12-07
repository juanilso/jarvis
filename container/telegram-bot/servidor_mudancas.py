"""🛠 Configurações no sistema do servidor (Ubuntu/Debian) por PROPOSTA que o dono aprova — firewall, MySQL, serviços.

O Jarvis continua sem poder alterar produção direto. Para mudar algo no sistema ele PROPÕE (aparece no 🗄 Alterações
no banco, junto das do banco):
  - script: o que fazer (bash), desfazer: como voltar (obrigatório), testes: como conferir (opcional),
  - arquivos: o que guardar antes (ex.: /etc/mysql/mysql.conf.d/mysqld.cnf, /etc/ufw),
  - rede: minutos do DESFAZER AUTOMÁTICO (padrão 5 quando mexe em firewall/rede/SSH/bind-address).
O dono aprova (painel com senha/📲 código, ou /aprovar_sql ID CÓDIGO no Telegram). Na execução:
  1. backup dos arquivos no servidor (~/.jarvis-backup/<id>/arquivos.tgz) + os scripts de desfazer;
  2. se mexe em rede: agenda o desfazer automático para daqui a N minutos (systemd-run; se não houver, sleep);
  3. roda o script (para no primeiro erro → desfaz na hora), roda os testes;
  4. abre uma conexão NOVA pelo Jarvis (SSH e, se houver, banco): funcionou → cancela o desfazer automático;
     não funcionou → o servidor volta sozinho no tempo marcado (nunca fica trancado para fora).
Bloqueado sempre: apagar o sistema, formatar disco, desligar/reiniciar, mexer em usuários/senhas, em
authorized_keys, desligar o SSH, baixar e executar script da internet.
"""
import hashlib
import json
import os
import re
import secrets
import shlex
import time

PROIBIDO = re.compile(
    r"\brm\s+-[a-z]*r[a-z]*f?[a-z]*\s+(/|/\*|/(bin|boot|etc|lib|root|usr|var|home)/?)(\s|$)|\bmkfs\b|\bdd\b[^\n]*\bof=/dev/|"
    r"\b(shutdown|reboot|poweroff|halt|init\s+[06]|telinit)\b|\b(userdel|usermod|passwd|chpasswd|deluser|visudo)\b|"
    r"authorized_keys|\b(systemctl|service)\s+(stop|disable|mask)\s+(ssh|sshd)\b|"
    r"\b(curl|wget)\b[^\n|]*\|\s*(sudo\s+)?(ba|z|da)?sh\b|:\(\)\s*\{|>\s*/dev/(sd|nvme|vd)", re.I)
REDE = re.compile(r"\b(ufw|iptables|ip6tables|nft|firewall-cmd|netplan|ifdown|ifup|bind-address|sshd_config|"
                  r"/etc/network|hosts\.allow|hosts\.deny|ListenAddress|Port\s+\d)", re.I)


class Erro(Exception):
    pass


def _hash(p):
    return hashlib.sha256(json.dumps([p["script"], p["desfazer"], p.get("testes", ""), p.get("arquivos", []),
                                      p.get("rede_min", 0)], sort_keys=True).encode()).hexdigest()


def propor(servidor, script, desfazer, motivo, testes="", arquivos=None, rede_min=None):
    import banco_mudancas as bm
    import servidores
    s = servidores.servidor(servidor)
    script, desfazer, testes = (str(x or "").strip() for x in (script, desfazer, testes))
    motivo = " ".join(str(motivo or "").split())[:400]
    if not script:
        raise Erro("script vazio")
    if not desfazer:
        raise Erro("toda mudança de sistema precisa do script de DESFAZER (--desfazer)")
    if len(motivo) < 5:
        raise Erro("diga o motivo (--motivo)")
    for nome, txt in (("script", script), ("desfazer", desfazer), ("testes", testes)):
        m = PROIBIDO.search(txt)
        if m:
            raise Erro(f"o {nome} tem um comando que eu nunca executo: “{m.group(0).strip()}”")
        if len(txt) > 20000:
            raise Erro(f"o {nome} está grande demais")
    arquivos = [a.strip() for a in (arquivos or []) if a and a.strip()]
    for a in arquivos:
        if not re.fullmatch(r"/[\w./@+-]+", a) or a in ("/", "/etc", "/root", "/home", "/var", "/usr"):
            raise Erro(f"caminho de backup inválido ou amplo demais: {a}")
    if rede_min is None:
        rede_min = 5 if REDE.search(script) else 0
    rede_min = max(0, min(int(rede_min), 60))
    p = {"id": secrets.token_hex(4), "servidor": servidor, "ambiente": s["ambiente"], "tipo": "SISTEMA",
         "tabela": "sistema", "motivo": motivo, "script": script, "desfazer": desfazer, "testes": testes,
         "arquivos": arquivos, "rede_min": rede_min, "linhas": 0, "total_tabela": 0, "amostra": [],
         "sql": script[:1500], "status": "nova", "criada": time.time(), "origem": "jarvis"}
    p["hash"] = _hash(p)
    bm._gravar(p)
    return p


def texto(p):
    t = (f"🛠 Proposta de configuração #{p['id']} — {p['servidor']} ({p['ambiente']})\nMotivo: {p['motivo']}\n"
         f"Script:\n{p['script'][:900]}\n\nDesfazer:\n{p['desfazer'][:400]}\n")
    if p.get("arquivos"):
        t += f"Backup antes: {', '.join(p['arquivos'])}\n"
    if p.get("rede_min"):
        t += f"Mexe em rede/firewall: se eu perder o acesso, o servidor se desfaz sozinho em {p['rede_min']} min.\n"
    return t


def _delim():
    return "JARVIS_" + secrets.token_hex(8).upper()


def _remoto_script(p, executar=True):
    """Script único que roda no servidor (como root; com sudo -n se o usuário não for root)."""
    d1, d2, d3, d4 = _delim(), _delim(), _delim(), _delim()
    pid = p["id"]
    arquivos = " ".join(shlex.quote(a) for a in p.get("arquivos", []))
    s = f"""set -u
B="$HOME/.jarvis-backup/{pid}"; mkdir -p "$B"; chmod 700 "$HOME/.jarvis-backup" "$B"
"""
    if executar:
        s += f"""ARQS=""; for a in {arquivos}; do [ -e "$a" ] && ARQS="$ARQS $a"; done
if [ -n "$ARQS" ]; then tar czPf "$B/arquivos.tgz" $ARQS || {{ echo "===ERRO backup"; exit 90; }}; fi
cat > "$B/desfazer.sh" <<'{d1}'
{p['desfazer']}
{d1}
cat > "$B/reverter.sh" <<'{d2}'
B="$(dirname "$0")"
[ -f "$B/arquivos.tgz" ] && tar xzPf "$B/arquivos.tgz"
bash "$B/desfazer.sh"
echo "revertido $(date)" > "$B/REVERTIDO"
{d2}
"""
        if p.get("rede_min"):
            s += f"""if command -v systemd-run >/dev/null 2>&1 && systemd-run --unit=jarvis-reverter-{pid} --on-active={int(p['rede_min'])}m /bin/bash "$B/reverter.sh" >/dev/null 2>&1; then
  echo "===AGENDADO systemd"
else
  nohup setsid bash -c "sleep {int(p['rede_min']) * 60}; bash '$B/reverter.sh'" >/dev/null 2>&1 &
  echo $! > "$B/reverter.pid"; echo "===AGENDADO sleep"
fi
"""
        s += f"""echo "===SCRIPT"
bash -e -o pipefail <<'{d3}'
{p['script']}
{d3}
C=$?; echo "===CODIGO $C"
if [ $C -ne 0 ]; then bash "$B/reverter.sh"; echo "===REVERTIDO_POR_ERRO"; exit 91; fi
"""
        if p.get("testes"):
            s += f"""echo "===TESTES"
bash -o pipefail <<'{d4}'
{p['testes']}
{d4}
T=$?; echo "===TESTES_CODIGO $T"
if [ $T -ne 0 ]; then bash "$B/reverter.sh"; echo "===REVERTIDO_POR_TESTE"; exit 92; fi
"""
    return s


def _ssh_bash(s, script, timeout=900):
    import servidores
    cmd = "bash -s" if s.get("usuario") == "root" else "sudo -n bash -s"
    return servidores._rodar(s, ["ssh"] + servidores._opcoes(s) + [f"{s['usuario']}@{s['host']}", cmd], timeout,
                             entrada=script)


def executar(p, quem):
    """Chamado por banco_mudancas.aprovar depois de conferir o código e o hash."""
    import banco_mudancas as bm
    import servidores
    if p["hash"] != _hash(p):
        raise bm.Erro("o script mudou depois de proposto: não executo")
    s = servidores.servidor(p["servidor"])
    code, saida = _ssh_bash(s, _remoto_script(p))
    log = saida[-6000:]
    if code in (90, 91, 92) or code != 0:
        motivo = {90: "o backup falhou (nada foi alterado)", 91: "o script deu erro — já desfiz",
                  92: "os testes falharam — já desfiz"}.get(code, f"a conexão/execução falhou (código {code})")
        p.update({"status": "falhou", "erro": motivo, "saida": log, "quem": quem})
        bm._gravar(p)
        raise bm.Erro(motivo + "\n" + log[-800:])
    # conexão NOVA: o Jarvis ainda entra no servidor (e no banco)?
    ok_acesso, detalhe = True, ""
    try:
        r = servidores.testar(p["servidor"])
        ok_acesso = "❌" not in r
        detalhe = r
    except Exception as e:  # noqa: BLE001
        ok_acesso, detalhe = False, str(e)[:300]
    if p.get("rede_min"):
        if ok_acesso:
            _ssh_bash(s, f"systemctl stop jarvis-reverter-{p['id']}.timer 2>/dev/null; systemctl reset-failed "
                         f"jarvis-reverter-{p['id']}.service 2>/dev/null; [ -f \"$HOME/.jarvis-backup/{p['id']}/reverter.pid\" ] && "
                         f"kill $(cat \"$HOME/.jarvis-backup/{p['id']}/reverter.pid\") 2>/dev/null; echo cancelado", 120)
        else:
            p.update({"status": "falhou", "erro": f"depois da mudança o Jarvis não conseguiu entrar ({detalhe[:200]}): "
                                                  f"o servidor volta sozinho em até {p['rede_min']} min", "saida": log,
                      "quem": quem})
            bm._gravar(p)
            raise bm.Erro(p["erro"])
    p.update({"status": "executada", "executada": time.time(), "afetadas": 0, "quem": quem, "saida": log,
              "backup_linhas": f"(no servidor) ~/.jarvis-backup/{p['id']}/arquivos.tgz"})
    bm._gravar(p)
    servidores._auditar(s, "sistema-aprovado", p["script"][:300], True, {"proposta": p["id"]})
    return (f"✅ Configuração #{p['id']} aplicada em {p['servidor']}."
            + (f" Acesso conferido depois da mudança: {detalhe.splitlines()[0] if detalhe else 'ok'}." if p.get("rede_min") else "")
            + f"\nBackup e desfazer no servidor: ~/.jarvis-backup/{p['id']}/ · para voltar: 🗄 → ⟲ Desfazer #{p['id']}")


def desfazer(p):
    import banco_mudancas as bm
    import servidores
    s = servidores.servidor(p["servidor"])
    code, saida = _ssh_bash(s, f"B=\"$HOME/.jarvis-backup/{p['id']}\"; [ -f \"$B/reverter.sh\" ] || {{ echo sem-backup; exit 3; }}; "
                               "bash \"$B/reverter.sh\"", 900)
    if code:
        raise bm.Erro("não consegui desfazer: " + saida[-400:])
    return f"⟲ Configuração #{p['id']} desfeita em {p['servidor']} (arquivos restaurados + script de desfazer)."


def cli(a):
    """jarvis-servidor propor-comando <srv> --motivo … --script arq.sh --desfazer arq.sh [--testes arq.sh]
    [--arquivos /etc/a,/etc/b] [--rede-min 5]"""
    import argparse
    ap = argparse.ArgumentParser(prog="jarvis-servidor propor-comando")
    ap.add_argument("servidor")
    ap.add_argument("--motivo", required=True)
    ap.add_argument("--script", required=True, help="arquivo .sh com o que fazer")
    ap.add_argument("--desfazer", required=True, help="arquivo .sh que volta como estava")
    ap.add_argument("--testes", help="arquivo .sh que confere (sai com erro se algo ficou errado)")
    ap.add_argument("--arquivos", default="", help="caminhos para backup, separados por vírgula")
    ap.add_argument("--rede-min", type=int)
    x = ap.parse_args(a)
    ler = lambda c: open(c, encoding="utf-8").read() if c else ""  # noqa: E731
    try:
        p = propor(x.servidor, ler(x.script), ler(x.desfazer), x.motivo, ler(x.testes),
                   [v for v in x.arquivos.split(",") if v.strip()], x.rede_min)
    except (Erro, OSError) as e:
        print(f"não propus: {e}")
        return 2
    print(texto(p))
    print(f"Proposta #{p['id']} enviada ao dono (Telegram + painel 🗄). Só executa quando ELE aprovar.")
    return 0
