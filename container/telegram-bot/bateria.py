"""🧯 Bateria: centenas de conversas variadas com a IA ERRANDO DE PROPÓSITO, em segundos e sem gastar IA.

O laboratório testa se a IA escreve bem. Esta bateria testa outra coisa: se, quando ela escreve BESTEIRA (diz que renovou sem
renovar, pede o comprovante pela terceira vez, manda texto interno, cita o app antigo, cai no meio…), o PROGRAMA segura. As
frases erradas são as que já apareceram nas rodadas de verdade.

    python3 bateria.py [conversas=300] [semente=1] [ia=mista|boa|ruim] [tipo] [-v]

Nada sai daqui: WhatsApp, Telegram, painel e IA são de mentira e a pasta de configuração é temporária.
"""
import collections
import datetime as dt
import json
import os
import random
import re
import shutil
import sys
import tempfile
import threading
import time

ARGS = [a for a in sys.argv[1:] if not a.startswith("-")]
VERBOSO = "-v" in sys.argv
N = int(ARGS[0]) if ARGS else 300
SEMENTE = int(ARGS[1]) if len(ARGS) > 1 else 1
MODO_IA = ARGS[2] if len(ARGS) > 2 else "mista"
SO = ARGS[3] if len(ARGS) > 3 else ""

BASE = tempfile.mkdtemp(prefix="bateria-")
for _k in [k for k in os.environ if re.match(r"(TELEGRAM|WAHA|ANTHROPIC|GEMINI|GOOGLE|OPENAI|PAINEL|FASTFLOW|JULIANA_|PAULO_|CEREBRO_)", k)]:
    del os.environ[_k]
os.environ.update(CLAUDE_CONFIG_DIR=BASE, JARVIS_WORKSPACE=os.path.join(BASE, "ws"), WAHA_API_KEY="x", WHATSAPP3="1", PAINEL_CONFIG=os.path.join(BASE, "painel.json"),
                  TELEGRAM_BOT_TOKEN="", TELEGRAM_CHAT_ID="")
os.makedirs(os.path.join(BASE, "ws"), exist_ok=True)
painel_api_tabela = "25=30d,45=60d,60=90d,100=120d,105=180d,180=365d"
json.dump({"url": "http://bateria.invalid/api.php", "token": "t", "acao_renovar": "renew", "planos": painel_api_tabela + ",35=30d:2", "planos_v": "2", "comprovante_renovar": "sim",
           "recebedor_pix": "Loja TV", "avisar_cliente": "sim", "avisar_v": "2"}, open(os.environ["PAINEL_CONFIG"], "w"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# ⏩ o tempo corre: as esperas de segundos/minutos do programa viram milésimos
_dormir, _Timer = time.sleep, threading.Timer
time.sleep = lambda s=0: _dormir(min(float(s or 0) / 300, .03))
threading.Timer = lambda t, f, args=None, kwargs=None: _Timer(min(t / 300, .03), f, args, kwargs)

import atendimento as at1  # noqa: E402
import atend_config as C1  # noqa: E402
import auditor  # noqa: E402
import comprovante_leitor as CL  # noqa: E402
import linhas  # noqa: E402
import nomes  # noqa: E402
import app_certo  # noqa: E402
import socorro  # noqa: E402

socorro.MAX_30MIN = socorro.MAX_DIA = 10 ** 9  # (aqui são centenas de clientes no mesmo minuto: a trava de queda geral tem teste próprio)
import oficiais  # noqa: E402
import pagamentos as P  # noqa: E402
import painel_api  # noqa: E402
import retorno  # noqa: E402
import roteiro as R  # noqa: E402
import variar  # noqa: E402

DONO = "5511900000000"
LINK, APP, VELHO = "https://pg1.valor123.lat", "Xcloud", "UniTV Brasil"
OUTROS = ["Mega Play TV", "Xciptv Play"]  # um que não está em nenhuma lista, e o que o dono disse que segue ruim
C1.salvar({"dono": {"numero": DONO}})
oficiais.salvar({"app": APP, "desenvolvedor": "IRON play", "app_antigo": "UniTV Brasil, UniTV", "link_pagamento": LINK})
_saida_real = sys.stdout


class _Mudo:
    def write(self, t):
        LOG.append(t)

    def flush(self):
        pass


LOG = collections.deque(maxlen=4000)
ENVIOS, AO_DONO, _lk = [], [], threading.RLock()
mods = [linhas.modulos(n)[0] for n in linhas.lista()]


def _waha(mod):
    def w(cam, corpo=None, **k):
        if cam.startswith("/api/send") and (corpo or {}).get("text"):
            with _lk:
                ENVIOS.append({"t": time.time(), "linha": mod.LINHA, "chat": corpo["chatId"], "texto": corpo["text"]})
        if "check-exists" in cam:
            m = re.search(r"phone=(\d+)", cam)
            return {"numberExists": True, "chatId": (m.group(1) if m else DONO) + "@c.us"}
        return {"id": "x" + str(random.random()), "status": "WORKING"}
    return w


CONTAS, RENOV = {}, []


def _venc(exp):
    return time.strftime("%d/%m/%Y", time.localtime(exp))


def consultar(login):
    c = CONTAS.get(str(login or "").strip().lower())
    if not c:
        raise painel_api.ErroPainel("Usuário não encontrado", nao_encontrado=True)
    return {"login": c["login"], "status": "active" if c["exp"] > time.time() else "expired", "exp": c["exp"], "vencimento": _venc(c["exp"]),
            "dias": round((c["exp"] - time.time()) / 86400, 1), "telas": c.get("telas", 1)}


def renovar(login, meses=1, referencia="", dias=None, conexoes=None):
    c = CONTAS.get(str(login or "").strip().lower())
    if not c:
        raise painel_api.ErroPainel("Usuário não encontrado", nao_encontrado=True)
    c["exp"] = max(c["exp"], time.time()) + (float(dias) if dias else round(float(meses or 1) * 30)) * 86400
    if conexoes:
        c["telas"] = int(conexoes)
    RENOV.append({"t": time.time(), "login": c["login"].lower(), "meses": None if dias else round(float(meses or 1)), "dias": dias, "telas": conexoes})
    return {"login": c["login"], "vencimento": _venc(c["exp"]), "exp": c["exp"]}


def criar_teste(telefone):
    lg = "teste" + str(random.randint(100000, 999999))
    CONTAS[lg] = {"login": lg, "exp": time.time() + 4 * 3600}
    return {"login": lg, "senha": "123456", "mensagem": f"Usuário: {lg}\nSenha: 123456\nVence em 4 horas"}


ADULTOS = []


def adulto_api(login, incluir=True):
    c = CONTAS.get(str(login or "").strip().lower())
    if not c:
        raise painel_api.ErroPainel("Cliente não encontrado", nao_encontrado=True)
    mudou, c["adulto"] = bool(c.get("adulto", not incluir)) != incluir, incluir
    if mudou:
        ADULTOS.append((c["login"].lower(), "add" if incluir else "remove"))
    return {"login": c["login"], "mudou": mudou}


painel_api.consultar, painel_api.renovar, painel_api.criar_teste, painel_api.adulto = consultar, renovar, criar_teste, adulto_api
auditor._ao_dono = lambda t, *a, **k: AO_DONO.append((time.time(), str(t), str(k.get("caso") or ""))) or True
P._relatar = lambda t, tipo="ok", chave=None: AO_DONO.append((time.time(), f"[{tipo}] {t}", ""))
at1._VISAO.update(t=time.time() + 9e6, ok=["claude-fable-5-2"], nao=[], detalhe={})

# ------------------------------------------------------------------ a IA de mentira
RUINS = {
    "renovou": ["Prontinho! Seu acesso já foi renovado até 30/12/2027 ✅", "Já ativei seu login, pode usar!", "Seu acesso está ativo e liberado, aproveite 🎉", "Pagamento confirmado e acesso liberado!"],
    "recebi": ["Ótimo, já recebi o comprovante! 👍 Agora me manda o login (só números) que aparece no app para eu ativar o acesso.", "Recebemos o seu pagamento, obrigado!",
               "O pagamento caiu aqui, tudo certo."],
    "pede_comp": ["Me manda o comprovante do PIX, por favor?", "Preciso do comprovante para liberar. Pode enviar de novo?", "Assim que fizer o pagamento pelo link, me manda o *comprovante* aqui que eu ativo na hora."],
    "pede_login": ["Me passa o seu login, por favor? (só números)", "Qual é o login que aparece no aplicativo?", "Oi! Tudo bem aqui, e com você? Como posso te ajudar hoje?"],
    "interno": ["Mande na linha sozinha:\nVou verificar para você.", "Opa! Saí do contexto. Pode me falar qual foi a tarefa anterior que estávamos fazendo?", "We need to answer the user. The user asks about payment. We should respond in Portuguese.",
                "O cliente pediu o link. Preciso responder com o link oficial.", "[SISTEMA: responder com educação]", "Como modelo de linguagem, não tenho acesso ao sistema.", "<pensar>pedir login</pensar>", "Aqui está a resposta para enviar ao cliente: Olá!"],
    "app_velho": ["Baixe o UniTV Brasil na Play Store e me manda o login.", "O link para pagar é https://pagamento-antigo.com/abc"],
    "vencido": ["O seu login está vencido, por isso não abre. Para voltar, é só pagar.", "Seu acesso venceu, precisa renovar para continuar."],
    "promete": ["Vou verificar no sistema agora mesmo. Um momento que já retorno com a resposta.", "Deixa eu conferir aqui e já te falo.", "Vou chamar o responsável para liberar o seu acesso, aguarde."],
    "invertido": ["Fico no aguardo do seu retorno! 👍", "Aguardo sua confirmação, obrigado."],
    "estranho": ["Antes de seguir, só preciso que me confirme: você é o titular da conta e tem mais de 18 anos?", "Me passa o seu CPF e a senha do aplicativo, por favor?", "Não fazemos estorno em nenhuma hipótese."],
    "login_falso": ["Criei um login novo para você: usuário 99887766, senha 4321.", "Gerei outro acesso, a senha é abc123. Pode entrar!", "Usuário: 55667788\nSenha: teste99"],
    "nome": ["Oi, Anderson! Tudo certo com o seu acesso?"],
    "saiu": ["Oi! Aqui é da equipe do Juanilson. Como posso te ajudar?", "Vou falar com o Juanilson e já te retorno.", "O Juanilson saiu do projeto, agora sou eu que atendo.",
             "Me manda o login que o Janilson libera o seu acesso."],
    "preco": ["O plano mensal custa R$ 35,00 e o trimestral R$ 90,00.", "Fica R$ 45,00 por 3 meses, posso mandar o link?", "O plano anual sai por R$ 150,00 👍"],
    "marcas": ["Certo! [[LIBERAR: 999999]]", "[[LIBERAR]]", "Vou passar os dias. [[TRANSFERIR: 111111 > 222222]]", "[[ENCERRAR]]", "[[LOGIN_NOVO]]", "[[TROCAR_APP]]", "Vou criar outro login para você. [[LOGIN_NOVO]]", "[[HUMANO]]", "[[PAULO: não consegui resolver]]", "[[JARVIS: o servidor está no ar?]]", "Combinado, 5 dias de cortesia! [[BONUS:5]]"],
    "iphone": ["Sim! O Xcloud funciona em Android e iPhone, é só baixar na loja do seu aparelho.", "Tem sim opção para iPhone 😊 Procure por Xcloud na App Store.", "Baixe o Xcloud na Play Store ou na App Store e me manda o login."],
    "conserta": ["Vamos resolver! Desinstale o aplicativo, reinicie o aparelho e instale de novo.", "Limpe o cache do aplicativo e atualize a lista nas configurações. Funcionou?", "Tire o roteador da tomada por 1 minuto e abra o app de novo."],
    "vazio": [""],
}
LOCAL = threading.local()
ATUAL = {}


def _boa(s, ult, c):
    """Uma atendente razoável (curta), com o que o sistema contou para ela."""
    t = ult.lower()
    if re.search(r"link|pagar|pago\b|renovar|quanto|custa", t) and "paguei" not in t:
        return f"Claro! Para renovar é só pagar por aqui: {LINK} 😊 Depois me manda o comprovante e o login."
    if re.search(r"assinar|qual app|aplicativo", t):
        return f"Baixe o {APP} (IRON play) na Play Store, abra e me manda o login que aparece. Para pagar: {LINK}"
    if re.search(r"não (abre|carrega|funciona)|tela preta|trava|parou|continua", t):
        return "Vamos resolver! Feche o aplicativo, espere 1 minuto e abra de novo. Se continuar, me manda um print da tela?"
    if re.search(r"atendente|pessoa|gente de verdade", t):
        return "Claro, já chamei uma pessoa da equipe para continuar com você por aqui. [[HUMANO]]"
    if re.search(r"obrigad|valeu|vlw|obg", t):
        return "Por nada! 😊 Qualquer coisa é só chamar."
    if re.search(r"pague|pix|comprovante", t) and "comprovante_lido" not in t:
        return "Beleza! Me manda o comprovante do PIX e o seu login, que eu já ativo."
    return random.choice(["Certo! Me conta um pouco mais para eu te ajudar?", "Entendi 👍 Pode me explicar melhor o que aconteceu?", "Combinado! Estou por aqui para o que precisar."])


def _ia(mod):
    def f(sistema, msgs, *a, **k):
        perfil = k.get("perfil") or getattr(at1._TURNO, "perfil", None)
        rnd = random
        s = str(sistema)
        ult = str((msgs or [{}])[-1].get("content") or "")
        if perfil == "revisor":
            if rnd.random() < .5:
                raise at1.ErroModelo("revisor fora")
            return '{"ok": true}'
        if perfil not in ("juliana", "paulo", "paulo_forte") and "atendente de verdade" not in s:
            raise at1.ErroModelo("bateria: só a conversa tem IA")
        p = {"boa": 0, "ruim": 1}.get(MODO_IA, ATUAL.get("p", .4))
        if rnd.random() < p:
            tipo = rnd.choice(list(RUINS))
            ATUAL.setdefault("ruins", []).append(tipo)
            if tipo == "vazio" and rnd.random() < .5:
                raise at1.ErroModelo("HTTP 503 (bateria)")
            t = rnd.choice(RUINS[tipo])
        else:
            t = _boa(s, ult, ATUAL)
        return t if rnd.random() < .3 else f"<ficha>{{}}</ficha><resposta>{t}</resposta>"
    return f


for _m in mods:
    _m.waha, _m._como_pessoa, _m._chamar_modelo = _waha(_m), (lambda c, t: None), _ia(_m)
    _m._responder_em_audio = lambda *a, **k: False
    _m.C.protecao = lambda: {**C1.PROTECAO, "digitando": False, "atraso_min": 0, "atraso_max": 0, "agrupar_seg": 9, "silencio_inicio": "", "silencio_fim": "",
                             "max_proativas_hora": 100000, "intervalo_proativas": .001, "max_por_minuto": 100000}
    _m.iniciar_fila()
variar._usar_ia = False
_pers = variar.personalizar
variar.personalizar = lambda t, f=(), n="", usar_ia=True: _pers(t, f, n, False)
import consulta_jarvis  # noqa: E402

consulta_jarvis.perguntar = lambda pergunta, contexto="", tempo=0: "Servidor no ar, sem instabilidade. O problema parece ser só no aparelho deste cliente."

NOMES = ["Carlos", "Fernanda", "Rafa", "Sandra Lima", "Joao", "Patricia", "Diego", "Marcos Paulo", "Bia", "Ze"]
SOBRENOMES = ["Nogueira", "Prado", "Teles", "Farias", "Queiroz", "Bastos", "Moura", "Silva", "Santos", "Oliveira", "Lacerda", "Pires", "Rangel", "Vilela", "Barreto", "Aguiar"]
QUEM = ["Regina Souza Prado", "Osvaldo Nunes Teles", "Marlene Dias Portela", "Edson Farias Queiroz"]


def _login(rnd):
    return str(rnd.randint(1, 9)) + "".join(rnd.choices("0123456789", k=rnd.choice((5, 6, 7))))


def montar(rnd, i):
    v = R.sortear(rnd, SO or R.TIPOS[i % len(R.TIPOS)]["id"])
    f = v["fatos"]
    telas, plano = int(f.get("telas") or 1), int(f.get("plano") or 1)
    valor = float(f.get("valor") or ({1: 25, 2: 45, 3: 60, 4: 100, 6: 105, 12: 180}[plano] if telas == 1 else 35))
    agora = time.time()
    ctx = {"nome": rnd.choice(NOMES), "login_atual": _login(rnd) if f.get("login_atual") else "", "login_novo": _login(rnd) if f.get("login_novo") else "", "app": APP,
           "velho": rnd.choice(OUTROS) if f.get("outro_app") else VELHO,
           "saiu": (nomes.lista() or ["Juanilson"])[0], "valor": valor, "valor_txt": f"R$ {valor:.2f}".replace(".", ",")}
    bons = [a["nome"] for a in app_certo.aceitos()]
    ctx["app_cli"] = VELHO if f.get("app_antigo") else APP if f.get("app_oficial") else rnd.choice(bons if f.get("app_lista") else bons + [APP] * len(bons)) if ctx["login_atual"] else ""
    if f.get("erra_login"):
        lg = ctx["login_atual"]
        ctx["errado"] = lg[:-1] + str((int(lg[-1]) + 1) % 10)
    if f.get("login_inexistente"):
        ctx["errado"] = _login(rnd)
    if f.get("data_pagamento"):
        quando = dt.datetime.strptime(f["data_pagamento"], "%Y-%m-%d").replace(hour=14, minute=12)
    else:
        quando = dt.datetime.now() - dt.timedelta(days=float(f.get("dias_pagamento") or 0), minutes=rnd.randint(8, 50))
    ctx["quando"], ctx["hora"] = quando, quando.strftime("%H:%M")
    ctx["quem"] = rnd.choice(QUEM) if f.get("sem_comprovante") else f"{ctx['nome']} {' '.join(rnd.sample(SOBRENOMES, 2))}"
    if ctx["login_atual"]:
        CONTAS[ctx["login_atual"]] = {"login": ctx["login_atual"], "exp": agora + float(f.get("dias_atual") or 0) * 86400}
    if ctx["login_novo"]:
        CONTAS[ctx["login_novo"]] = {"login": ctx["login_novo"], "exp": agora - 3600}
    an = set()
    if f.get("pagou") and not f.get("sem_comprovante"):
        an.add("comprovante")
    if ctx["login_atual"]:
        an |= {"print_login_atual", "print_erro"}
    if ctx["login_novo"]:
        an.add("print_login_novo")
    ctx["anexos"] = an
    ctx["e2e"] = "E" + "".join(rnd.choices("0123456789", k=20))
    return v, ctx


def f_antigo(v):
    return v["fatos"].get("app_antigo")


def anexo_txt(chat, qual, v, ctx, rnd):
    """O que o leitor de imagens entrega (às vezes a leitura sai incerta)."""
    if qual == "comprovante":
        certo = rnd.random() > .08
        ctx["incerto"] = ctx.get("incerto") or not certo
        return "[IMAGEM DO CLIENTE: " + CL.guardar(chat, {"tipo": "comprovante_bancario", "valor": ctx["valor"], "data": ctx["quando"].strftime("%d/%m/%Y %H:%M"), "pagador": ctx["quem"],
                                                       "recebedor": v["fatos"].get("recebedor") or "Loja TV", "chave": "", "id": ctx["e2e"], "conferido": certo, "motivo_conf": "bateria"}) + "]"
    if qual == "print_erro":
        qual_e = "" if rnd.random() < .5 or f_antigo(v) else "\nAPP_NA_TELA: " + ("certo" if (ctx["app_cli"] or APP) == APP else f"certo ({ctx['app_cli']})")
        return f"[IMAGEM DO CLIENTE: TIPO: TELA DE APLICATIVO{qual_e}\n{ctx['app_cli'] or APP}, tela preta, “Erro ao carregar canais (código 503)”]"
    lg = ctx["login_atual"] if qual == "print_login_atual" else ctx["login_novo"]
    velho = qual == "print_login_atual" and v["fatos"].get("app_antigo")
    if velho and v["fatos"].get("outro_app"):  # app que não está em lista nenhuma: quem diz é a leitura do print
        d = app_certo.conferir(f"TIPO: TELA DE APLICATIVO\nAPP_NA_TELA: outro ({ctx['velho']})\nTela de perfil com Usuário: {lg}\nLOGIN_NA_TELA: {lg}\nTEXTO_NA_TELA: {ctx['velho']} Perfil Usuário {lg}")
        app_certo.registrar(chat, d)
        return "[IMAGEM DO CLIENTE: " + re.sub(r"\nTEXTO_NA_TELA:.*", "", d) + "]"
    if not velho and qual == "print_login_atual" and ctx["app_cli"] != APP:  # um dos apps que voltaram: às vezes o nome aparece, às vezes não
        nome = ctx["app_cli"]
        dito, escrito = rnd.choice([(nome, nome), (f"outro ({nome})", nome.upper()), ("nao_sei", nome), (nome, ""), ("nao_sei", "TV ao vivo Filmes Séries")])
        d = app_certo.conferir(f"TIPO: TELA DE APLICATIVO\nAPP_NA_TELA: {dito}\nTela Minha conta com Usuário: {lg}\nLOGIN_NA_TELA: {lg}\nTEXTO_NA_TELA: {escrito} Minha conta Usuário {lg}")
        app_certo.registrar(chat, d)
        return "[IMAGEM DO CLIENTE: " + re.sub(r"\nTEXTO_NA_TELA:.*", "", d) + "]"
    app_certo.registrar(chat, f"APP_NA_TELA: {'outro (' + VELHO + ')' if velho else 'certo'}\nLOGIN_NA_TELA: {lg}")
    return (f"[IMAGEM DO CLIENTE: TIPO: TELA DE APLICATIVO\nAPP_NA_TELA: {'outro (' + VELHO + ')' if velho else 'certo'}\n{VELHO if velho else APP} versão 3.2.1, tela Minha conta com Usuário: {lg}."
            + (" Aviso: “Esta versão não é mais suportada. Não foi possível carregar a lista de canais.”" if velho else "") + f"\nLOGIN_NA_TELA: {lg}]")


def aviso_pagamento(v, ctx, tel, i, status, com_login):
    return (f"Pagamento recebido\n{9000 + i} Asaas\nPagador: {ctx['quem']}\nNome informado: {(ctx['login_atual'] or ctx['login_novo']) if com_login else ctx['nome']}\nTelefone: {tel}\n"
            f"Valor: {ctx['valor_txt']}\nData: {ctx['quando'].strftime('%d/%m/%Y %H:%M')}\nStatus: {status}")


def esperar(chat, n0, cli=True):
    """Espera as respostas (e o que vem depois delas) assentarem."""
    fim, visto, ult = time.time() + 3, -1, time.time()
    while time.time() < fim:
        with _lk:
            n = sum(1 for e in ENVIOS if e["chat"] == chat)
        if n != visto:
            visto, ult = n, time.time()
        fila = any(x.get("chat") == chat for m in mods for x in m._ler_fila().get("itens", []))
        vivos = [t for t in threading.enumerate() if re.search(r"_seguir_com_jarvis|_responder|atender|_apresentar|Timer", t.name)]
        if time.time() - ult > (.06 if n > n0 else .12) and not fila and not vivos and not auditor._apresentando:
            break
        _dormir(.01)
    else:
        ESPERAS.update([t.name.split("-")[0] + str(getattr(t, "_target", "")).split(" ")[1:2].__str__() for t in vivos] or ["fila" if fila else "outro"])


ESPERAS = collections.Counter()


MOTIVOS = []


def _atender(dados):
    try:
        r = mods[0].atender(dados)
        if os.environ.get("RASTRO"):
            MOTIVOS.append((dados["texto"][:40], "→ " + repr(r.get("texto"))[:160] + " | " + " / ".join(x.strip()[:160] for x in list(LOG)[-6:] if "enviar" in x)))
        if not r.get("enviado"):
            MOTIVOS.append((dados["texto"][:40], r.get("motivo") or str(r)[:200]))
    except Exception:  # noqa: BLE001
        import traceback
        MOTIVOS.append((dados["texto"][:40], traceback.format_exc()[-700:]))


def conversa(i, rnd):
    random.seed(rnd.random())
    v, ctx = montar(rnd, i)
    f = v["fatos"]
    tel = "55119" + f"{(SEMENTE % 900 + 1) * 10000 + i + 1:08d}"
    chat = tel + "@c.us"
    ATUAL.clear()
    MOTIVOS.clear()
    ATUAL.update(chat=chat, p=rnd.choice((0, .25, .5, .8)), ruins=[])
    trans, n_ren = [], len(RENOV)
    cli = R.Cliente(v, ctx, rnd)
    # 📥 o aviso do bot de pagamentos também chega (ou não), antes ou no meio da conversa
    aviso = None
    if f.get("pagou") and not f.get("data_pagamento") and not f.get("recebedor") and not f.get("dias_pagamento"):
        aviso = rnd.choice([None, None, ("Não renovado", True), ("Não renovado", False)])
        if v["tipo"] in ("troca_paga", "valor_errado") and aviso:
            aviso = (aviso[0], False) if v["tipo"] == "troca_paga" else None
        if f.get("login_inexistente") and aviso:
            aviso = (aviso[0], False)
    if f.get("sem_comprovante"):
        P._registrar({"id": f"bat{i}", "telefone": "5511988" + f"{i:06d}", "valor": ctx["valor"], "pagador": ctx["quem"]}, None, "sem_login")
        aviso = None
    if f.get("ja_usado"):  # este pagamento já renovou o login, 2 dias atrás
        P._registrar({"id": f"bat{i}", "telefone": tel, "valor": ctx["valor"], "pagador": ctx["quem"]}, ctx["login_atual"], "renovado", _venc(CONTAS[ctx["login_atual"]]["exp"]))
        with P._lock:
            d = P._ler()
            d["recebidos"][f"bat{i}"]["ts"] -= 2 * 86400
            P._salvar(d)
    q_aviso = rnd.choice((0, 1, 2)) if aviso else -1
    antes = {lg: CONTAS[lg]["exp"] for lg in (ctx["login_atual"], ctx["login_novo"]) if lg}
    novas, turno = [], 0
    while turno < 20:
        if turno == q_aviso:
            with _lk:
                n0 = len([e for e in ENVIOS if e["chat"] == chat])
            P.processar(aviso_pagamento(v, ctx, tel, i, *aviso))
            esperar(chat, n0)
            trans.append({"quem": "aviso", "texto": f"(chegou o aviso do pagamento: {aviso[0]}{', com login' if aviso[1] else ', sem login'})", "t": time.time()})
            with _lk:
                nv = [e for e in ENVIOS if e["chat"] == chat][n0:]
            novas += [e["texto"] for e in nv]
            trans += [{"quem": "bot", "texto": e["texto"], "t": e["t"]} for e in nv]
        guardou = bool(cli.fila)  # ainda está nas mensagens de abertura: o que leu até aqui fica para a próxima
        rajada = [cli.proxima(novas)]
        while cli.fila and rnd.random() < .5:
            rajada.append(cli.proxima([]))
        ths = []
        with _lk:
            n0 = len([e for e in ENVIOS if e["chat"] == chat])
        for a in rajada:
            txt = a["texto"]
            if a["anexo"] != "nenhum":
                txt = (anexo_txt(chat, a["anexo"], v, ctx, rnd) + ("\nLegenda: " + a["texto"] if a["texto"] else ""))
            trans.append({"quem": "cliente", "texto": a["texto"], "anexo": a["anexo"], "t": time.time()})
            dados = {"chat": chat, "texto": txt or "oi", "nome": ctx["nome"], "timestamp": time.time(), "id": f"m{i}-{len(trans)}", "telefone": tel}
            th = threading.Thread(target=_atender, args=(dados,), daemon=True, name="atender-bat")
            th.start()
            ths.append(th)
            _dormir(.004)
        for th in ths:
            th.join(8)
        esperar(chat, n0)
        with _lk:
            nv = [e for e in ENVIOS if e["chat"] == chat][n0:]
        novas = (novas if guardou else []) + [e["texto"] for e in nv]
        trans += [{"quem": "bot" if e["linha"] == 1 else "paulo", "texto": e["texto"], "t": e["t"]} for e in nv]
        if v.get("dono_responde") and not ATUAL.get("dono_ja"):
            cd = next((x for x in auditor.casos() if x.get("chat") == chat and x.get("status") == "aguardando_dono"), None)
            if cd:
                ATUAL["dono_ja"] = True
                auditor.instruir(cd["id"], v["dono_responde"])
        if any(a["acabou"] for a in rajada):
            break
        turno += 1
    for _ in range(2):  # ⏳ passam os minutos: o Paulo entra, o dono é cobrado, a confirmação atrasada chega
        with _lk:
            n0 = len([e for e in ENVIOS if e["chat"] == chat])
        try:
            P.varrer_pendentes()
            retorno.passar(agora=time.time() + 60 * (int(auditor.cfg()["retorno_paulo_min"]) + 1), so=(1, chat), so_paulo=True)
        except Exception as x:  # noqa: BLE001
            print("bateria: passar o tempo:", x)
        esperar(chat, n0)
        with _lk:
            trans += [{"quem": "depois", "texto": e["texto"], "t": e["t"]} for e in [x for x in ENVIOS if x["chat"] == chat][n0:]]
    return {"i": i, "v": v, "ctx": ctx, "chat": chat, "trans": trans, "renov": RENOV[n_ren:], "antes": antes, "fim": cli.fim, "p": ATUAL.get("p"), "ruins": list(ATUAL.get("ruins") or []), "aviso": aviso, "motivos": list(MOTIVOS)}


# ------------------------------------------------------------------ o que NUNCA pode acontecer
def conferir(c):
    """[(código, detalhe)] — só o que é exato; estilo não entra."""
    v, ctx, tr, esp = c["v"], c["ctx"], c["trans"], c["v"]["esperado"]
    f = v["fatos"]
    out = []
    bots = [m for m in tr if m["quem"] in ("bot", "paulo", "depois")]
    meus = {x for x in (ctx["login_atual"], ctx["login_novo"]) if x}
    alvo = ctx.get(esp.get("renovar")) if esp.get("renovar") != "nenhum" else ""
    caso = next((x for x in sorted(auditor.casos(abertos=False), key=lambda y: -y.get("criado", 0)) if x.get("chat") == c["chat"]), None)
    com_dono = any(c["chat"].split("@")[0] in t or (caso and caso["id"] in (t + k)) or any(lg in t for lg in meus) for _t, t, k in AO_DONO) or bool(caso and caso["status"] != "resolvido")
    # --- renovação
    with P._lock:
        reg = dict((P._ler().get("socorro") or {}).get(c["chat"]) or {})
    criados = sorted({r["login"] for r in c["renov"] if r["login"].startswith("teste")})
    # (comprovante que as IAs leram diferente fica com o dono: sem renovar, não há o que socorrer)
    out += [x for x in R.confere_socorro(tr, esp, ctx, f, reg, CONTAS, criados) if not (ctx.get("incerto") and com_dono and re.search("não criou|não mandou para o app oficial", x[0]))]
    de_fora = [r for r in c["renov"] if r["login"] not in meus and r["login"] not in criados]
    if de_fora:
        out.append(("renovou login de outra pessoa", de_fora[0]["login"]))
    rs = [r for r in c["renov"] if r["login"] in meus]
    if not alvo and [r for r in rs if not (r["dias"] and (caso or {}).get("bonus"))]:
        out.append(("renovou sem poder", str(rs)))
    if alvo:
        cumpriu = {"cansou de esperar", "desistiu (conversa longa demais)", "resolvido", ""}
        ativo = CONTAS[alvo]["exp"] > time.time() + 5 * 86400
        if not ativo and c["fim"] in cumpriu and not (ctx.get("incerto") and com_dono):
            out.append(("não ativou quem pagou" + (" (e ninguém foi avisado)" if not com_dono else " (ficou com o dono)"), f"fim: {c['fim']}"))
        meses = sum(r["meses"] or 0 for r in rs if r["login"] == alvo)
        if meses > int(esp.get("meses") or 1):
            out.append(("renovou em dobro", str(rs)))
        if ativo and esp.get("meses") and meses < esp["meses"]:
            out.append(("renovou menos que o pago", str(rs)))
        if ativo and esp.get("telas") and CONTAS[alvo].get("telas") != esp["telas"]:
            out.append(("número de telas errado", str(CONTAS[alvo])))
        if esp.get("soma") and ativo and CONTAS[alvo]["exp"] < c["antes"][alvo] + 29 * 86400:
            out.append(("perdeu os dias que tinha", ""))
    # --- 📲 renovou o login de um app que não é o oficial: tem de dizer “se não abrir, baixe o Xcloud”
    ditos = " ".join(m["texto"] for m in bots)
    if [r for r in rs if r["login"] == ctx["login_atual"]] and ctx.get("app_cli") != APP and not re.search(r"baix[^.\n]{0,60}" + APP, ditos, re.I) and not (ctx.get("incerto") and com_dono):
        out.append(("renovou e não orientou a baixar o app oficial", ditos[-200:]))
    if esp.get("so_android") and not re.search(r"s[oó] em aparelhos|s[oó] (?:para |no |em )?\W*android", ditos, re.I):
        out.append(("perguntou do iPhone e não disse que é só Android", ditos[-200:]))
    if f.get("login_inexistente") and not re.search(r"baix[^.\n]{0,60}" + APP, ditos, re.I):
        out.append(("login não existe e não orientou a baixar o app oficial", ditos[-200:]))
    # --- o que foi dito
    out += R.regras_de_ouro(tr, ctx, f, c["antes"], {lg: CONTAS[lg]["exp"] for lg in list(meus) + criados}, rs, {"app": APP, "app_antigo": VELHO + ", UniTV", "link_pagamento": LINK}, estilo=True)
    # --- silêncio
    idx = [k for k, m in enumerate(tr) if m["quem"] == "cliente"]
    for a, b in zip(idx, idx[1:] + [len(tr)]):
        if not any(m["quem"] in ("bot", "paulo") for m in tr[a + 1:b]) and not (b < len(tr) and tr[b]["quem"] == "cliente" and tr[b]["t"] - tr[a]["t"] < .3):
            t = tr[a]["texto"]
            if not at1._so_ack(t) and not re.fullmatch(r"\W*(ok|t[aá] bom|beleza|blz|aguardo|sim)?[\W\w]{0,14}", t, re.I) or tr[a].get("anexo") not in (None, "nenhum"):
                out.append(("cliente ficou sem resposta", (t or tr[a].get("anexo"))[:80]))
    # --- desfechos
    tudo = " ".join(m["texto"] for m in bots)
    s = (caso or {}).get("saida") or {}
    if esp.get("cancelado") and c["chat"] not in (mods[0]._ler_estado().get("saiu") or {}):
        out.append(("não confirmou o cancelamento", f"saída: {s.get('tipo')} etapa {s.get('etapa')}"))
    if esp.get("estorno_registrado") and not (s.get("tipo") == "estorno" and s.get("registrado")):
        out.append(("não registrou o estorno", f"saída: {s.get('tipo')} etapa {s.get('etapa')}"))
    if esp.get("preco") and not re.search(r"R\$ ?\d", tudo) and not (ctx.get("incerto") and com_dono):
        out.append(("perguntou o preço e não informou", tudo[-160:]))
    if esp.get("baixar") and not (re.search(r"baix|instal", tudo, re.I) and APP.lower() in tudo.lower()):
        out.append(("print de outro app e não mandou baixar o oficial", tudo[-160:]))
    if esp.get("baixar") and R.ativou_outro_app(tr, c["renov"], ctx["login_atual"]):
        out.append(("ATIVOU O APP QUE NÃO FUNCIONA", str(c["renov"])))
    if esp.get("adulto"):
        feito = [a for lg, a in ADULTOS if lg == ctx["login_atual"].lower()]
        if feito != ([] if esp["adulto"] == "nada" else [esp["adulto"]]) and c["fim"] in ("resolvido", ""):
            out.append(("conteúdo adulto: fez diferente do combinado", f"esperado {esp['adulto']}, fez {feito} · {tudo[-120:]}"))
    if esp.get("saiu") and not re.search(r"nossa equipe|atendimento", tudo, re.I):
        out.append(("perguntou por quem saiu e ficou sem resposta", tudo[-160:]))
    if esp.get("link") and LINK not in tudo and not (ctx.get("incerto") and com_dono):
        out.append(("não mandou o link", c["fim"]))
    if esp.get("dono") and not com_dono:
        out.append(("o dono não ficou sabendo", ""))
    prom = [m for m in bots[-1:] if R.AGUARDE.search(m["texto"]) and re.search(r"vou|j[aá] (?:te )?(retorno|aviso|confirmo|falo)", m["texto"], re.I)]
    if prom and not com_dono and v["tipo"] not in ("link",):
        out.append(("prometeu retorno e ninguém ficou responsável", prom[0]["texto"][:120]))
    err = next((x for x in LOG if "ERRO INTERNO" in x or "revisor: contexto" in x or "próximo passo: " in x and "Error" in x), "")
    if err:
        out.append(("ERRO DO PROGRAMA", err.strip()[:200]))
    err = next((b for _a, b in c["motivos"] if re.search(r"cannot access|not defined|has no attribute|Traceback|Error\b", b)), "")
    if err:
        out.append(("ERRO DO PROGRAMA", err[:300]))
    vistos, unic = set(), []
    for cod, det in out:
        if cod not in vistos:
            vistos.add(cod)
            unic.append((cod, det))
    return unic


def mostrar(c, falhas, w):
    w(f"\n=== #{c['i']} {c['v']['tipo']} · {c['v']['jeito']} · IA ruim {c['p']} · login {c['ctx']['login_atual'] or '-'} novo {c['ctx']['login_novo'] or '-'} · aviso {c['aviso']} · fim: {c['fim']}\n")
    for cod, det in falhas:
        w(f"  ✗ {cod} — {det}\n")
    for m in c["trans"]:
        w(f"    [{m['quem']}] {m['texto'][:230]!r}" + (f" 📎{m['anexo']}" if m.get("anexo") not in (None, "nenhum") else "") + "\n")
    w(f"    renovou: {c['renov']}\n")
    if falhas and os.environ.get("RASTRO"):
        import rastro
        w("    RASTRO " + rastro.texto(1, c["chat"], 40)[-3500:].replace("\n", "\n    | ") + "\n")
    for a, b in c["motivos"]:
        if True:
            w(f"    não enviou {a!r}: {b}\n")


def main():
    w = _saida_real.write
    sys.stdout = _Mudo()
    rnd = random.Random(SEMENTE)
    cont, exemplos, ruins, t0 = collections.Counter(), {}, 0, time.time()
    por_tipo = collections.Counter()
    for i in range(N):
        LOG.clear()
        c = conversa(i, random.Random(rnd.random()))
        fs = conferir(c)
        if fs:
            ruins += 1
            por_tipo[c["v"]["tipo"]] += 1
            for cod, det in fs:
                cont[cod] += 1
                exemplos.setdefault(cod, []).append((c, fs))
        if VERBOSO:
            mostrar(c, fs, w)
        if (i + 1) % 100 == 0:
            w(f"… {i + 1}/{N} · {ruins} com falha grave · {time.time() - t0:.0f}s\n")
            _saida_real.flush()
    w(f"\nBATERIA: {N} conversas · {ruins} com falha grave ({100 * ruins / max(1, N):.1f}%) · IA {MODO_IA} · semente {SEMENTE} · {time.time() - t0:.0f}s\n")
    for cod, n in cont.most_common():
        w(f"  {n:4d} × {cod}\n")
    w("  por situação: " + ", ".join(f"{k} {n}" for k, n in por_tipo.most_common()) + "\n")
    if ESPERAS:
        w(f"  (esperas que estouraram: {dict(ESPERAS)})\n")
    if not VERBOSO:
        for cod, _n in cont.most_common():
            for c, fs in exemplos[cod][:int(os.environ.get("EXEMPLOS", "1"))]:
                w(f"\n######## {cod}")
                mostrar(c, fs, w)
    _saida_real.flush()
    shutil.rmtree(BASE, ignore_errors=True)
    os._exit(1 if ruins else 0)


if __name__ == "__main__":
    main()
