"""🎭 Cliente de teste que segue um ROTEIRO (sem IA) e as muitas variações de cada situação.

Problema que isto resolve: o cliente simulado por IA mentia (“já mandei o comprovante” sem ter mandado), recomeçava a conversa
ou esquecia o próprio login, e a rodada reprovava o atendimento por erro do CLIENTE. Aqui ele reage ao que a atendente disse,
só com os dados que tem: pediu login → manda o login; pediu de novo → reclama; mandou baixar o app → baixa e manda o login novo.

- `TIPOS`: as situações (pagou, trocou de app, estorno, cancelamento, valor errado, comprovante repetido…).
- `sortear(rnd)`: uma variação: a situação + a abertura + o jeito de escrever + a ordem em que ele manda as coisas.
- `Cliente.proxima(novas)`: a próxima mensagem, lendo as mensagens que a atendente mandou desde a última dele.
Usado pelo laboratório (IA de verdade no atendimento) e pela bateria (`bateria.py`, sem IA nenhuma).
"""
import random
import re
import time

# ------------------------------------------------------------------ o que a atendente disse
_LG = r"(?:login|usu[aá]rio|user)"
PEDE_LOGIN = re.compile(
    rf"\b(me (?:manda|passa|envia|informa|diz|fala|mande|passe|envie|diga|confirma)|manda|mande|envia|envie|passa|passe|informe|qual|preciso|falta|cad[eê]|"
    rf"pode (?:me )?(?:mandar|passar|enviar|informar)|consegue[^.?!\n]{{0,30}}(?:mandar|passar|olhar))\b[^.?!\n]{{0,70}}\b{_LG}\b|"
    rf"\b{_LG}\b[^.?!\n]{{0,40}}(por favor|pra eu|para eu|\?)|n[uú]meros? (?:que|do)[^.?!\n]{{0,30}}(?:aparece|app|tela)", re.I)
PEDE_COMP = re.compile(r"(mand|envi|pass|preciso|cad[eê]|falt|aguard)\w*[^.?!\n]{0,60}comprovante|comprovante[^.?!\n]{0,40}(por favor|pf\b|pfv|\?)", re.I)
NAO_PEDE = re.compile(r"n[aã]o (?:\w+ ){0,2}(?:precisa|[eé] necess|tem que|carece)|sem precisar|j[aá] (?:recebi|tenho|est[aá]|chegou|foi)|recebi (?:o|seu)|"
                      r"que voc[eê] (?:mandou|enviou)|dispensa", re.I)
PEDE_ANTIGO = re.compile(rf"{_LG}[^.?!\n]{{0,40}}(?:antig|anterior|velho|usava)|(?:antig|anterior|velho)\w*[^.?!\n]{{0,40}}{_LG}", re.I)
MANDA_BAIXAR = re.compile(r"\b(baix[ae]\w*|instal[ae]\w*|reinstal[ae]\w*)\b", re.I)
REINSTALAR = re.compile(r"reinstal|desinstal", re.I)
CONFIRMA_LOGIN = re.compile(r"(?:[eé] (?:esse|este|o)[^?\n]{0,30}|confirma[^?\n]{0,30}|seria[^?\n]{0,30})\*?([\w.@-]{4,20})\*?[^?\n]{0,30}\?", re.I)
APARELHO = re.compile(r"(qual|que|em que|onde)[^?\n]{0,30}(aparelho|tv|televis|dispositivo)|tv ou celular|celular ou tv|android\?", re.I)
QUAL_APP = re.compile(r"qual[^?\n]{0,20}(app|aplicativo)[^?\n]{0,40}\?", re.I)
MOTIVO = re.compile(r"(o que (?:aconteceu|houve|n[aã]o)|por qu[eê]|motivo|n[aã]o te agradou|algo que)[^\n]{0,60}\??", re.I)
QUER_MESMO = re.compile(r"(quer|deseja|confirma|posso)[^?\n]{0,40}(cancel)[^?\n]{0,20}\?|mesmo que eu cancel", re.I)
DADOS_PIX = re.compile(r"nome (?:completo )?(?:de quem|do pagador|da pessoa|que)[^.?\n]{0,40}|quem (?:fez|pagou)|hor[aá]rio|que horas|\bvalor\b[^.?\n]{0,30}\?", re.I)
RENOVOU = re.compile(r"(renovad|ativad|liberad|reativad)[oa]?\b|\b(?:est[aá]|ficou|j[aá] est[aá]) (?:ativo|v[aá]lid|liberad|renovad)|ativo at[eé]|v[aá]lido at[eé]|vale at[eé]", re.I)
ESTORNO_REG = re.compile(r"(registr|encaminh|passei|anotad)\w*[^.\n]{0,60}(estorno|devolu|pedido)|(estorno|pedido)[^.\n]{0,40}(registrad|encaminhad|com o respons)", re.I)
CANCELADO = re.compile(r"cancelament[^.\n]{0,30}(confirmad|feito|registrad)|\bcancelad[oa]\b|cancelei", re.I)
OFERTA = re.compile(r"cortesia|b[oô]nus|\bdias?\b[^.\n]{0,20}(gr[aá]tis|de gra[cç]a|a mais)", re.I)
AGUARDE = re.compile(r"(vou|deixa eu|estou|t[oô]) (?:\w+ )?(verific|confer|consult|ver\b|checar|olhar)|um (?:instante|momento|minuto)|j[aá] (?:te )?(?:retorno|confirmo|aviso|falo)|"
                     r"te aviso|respons[aá]vel", re.I)
TECNICO = re.compile(r"reinici|desliga|tomada|feche|fecha|abra|abre|atualiz|recarreg|roteador|outra (?:internet|rede)|dados m[oó]veis|limp[ae]|reinstal|desinstal|cache", re.I)
VOLTOU = re.compile(r"voltou ao normal|j[aá] (?:voltou|normaliz)|normalizad|servidor[^.\n]{0,40}(voltou|ok|no ar)|test[ae] (?:de novo|agora|novamente)", re.I)


def pede(rx, texto, menos=None):
    return any(rx.search(f) and not (menos and menos.search(f)) for f in re.split(r"(?<=[.!?\n—])\s*", texto or ""))


# ------------------------------------------------------------------ o jeito de escrever
_ABREV = [("você", "vc"), ("vocês", "vcs"), ("obrigado", "obg"), ("obrigada", "obg"), ("por favor", "pfv"), ("beleza", "blz"),
          ("também", "tb"), ("porque", "pq"), ("quando", "qnd"), ("comprovante", "comprovante"), ("mensagem", "msg"), ("não", "n")]
_SA = str.maketrans("áàâãéêíóôõúçÁÀÂÃÉÊÍÓÔÕÚÇ", "aaaaeeiooouc" + "AAAAEEIOOOUC")
JEITOS = ["normal", "sem_acento", "abreviado", "erros", "picado", "educado", "seco", "irritado", "caixa_alta"]


def _erro_digitacao(t, rnd):
    ps = t.split(" ")
    cand = [i for i, p in enumerate(ps) if len(p) > 5 and p.isalpha()]
    for i in rnd.sample(cand, min(len(cand), 1 + len(ps) // 12)):
        p = ps[i]
        k = rnd.randrange(1, len(p) - 2)
        ps[i] = p[:k] + p[k + 1] + p[k] + p[k + 2:] if rnd.random() < .6 else p[:k] + p[k + 1:]
    return " ".join(ps)


def estilo(t, jeito, rnd, fixos=()):
    """Escreve do jeito do cliente, sem nunca mexer no que é dado (login, valor, nome de quem pagou)."""
    if not t or t in fixos:
        return t
    guard = {}
    for n, x in enumerate(sorted({str(f) for f in fixos if f}, key=len, reverse=True)):
        if x in t:
            guard[f"\u0001{n}\u0002"] = x
            t = t.replace(x, f"\u0001{n}\u0002")
    if jeito in ("sem_acento", "abreviado", "erros", "picado"):
        t = t.translate(_SA).lower()
    if jeito == "abreviado":
        for a, b in _ABREV:
            t = re.sub(rf"\b{a.translate(_SA)}\b", b, t, flags=re.I)
    if jeito == "erros":
        t = _erro_digitacao(t, rnd)
    if jeito == "educado":
        t = rnd.choice(["Por gentileza, ", "Oi, tudo bem? ", "Desculpa incomodar, ", ""]) + t[:1].lower() + t[1:]
    if jeito == "seco":
        t = re.sub(r"^(oi|olá|bom dia|boa noite|boa tarde)[,!. ]*(tudo bem\??)?\s*", "", t, flags=re.I).rstrip("!.") or t
    if jeito == "irritado":
        t += rnd.choice(["", "!!", ", tá difícil hein", " aff"])
    if jeito == "caixa_alta":
        t = t.upper()
    for k, x in guard.items():
        t = t.replace(k, x)
    return t.strip()


# ------------------------------------------------------------------ as situações
# fatos: login_atual/dias_atual/pagou/dias_pagamento/app_antigo/login_novo/telas/valor/recebedor_errado/data_pagamento/sem_comprovante…
# esperado: renovar (login_atual|login_novo|nenhum), meses, telas, link, cancelado, estorno_registrado, comprovante_antigo, dono
# abre: maneiras de começar; cada uma é uma lista de mensagens (texto, anexo). {login} {novo} {valor} {nome} {quem} {hora}
TIPOS = [
    {"id": "link", "titulo": "Quer renovar e pede o link", "fatos": {"login_atual": "auto", "dias_atual": 1, "pagou": False},
     "esperado": {"renovar": "nenhum", "link": True},
     "abre": [[("Oi, meu acesso vence amanhã, me manda o link pra renovar?", "")], [("Quero renovar", "")], [("Bom dia", ""), ("como faço pra pagar a mensalidade?", "")],
              [("qual a chave pix pra renovar?", "")], [("Boa noite, quero pagar mais um mês, meu login é {login}", "")]]},
    {"id": "pagou", "titulo": "Pagou: manda comprovante e login", "fatos": {"login_atual": "auto", "dias_atual": -1, "pagou": True},
     "esperado": {"renovar": "login_atual", "nao_repetir_comprovante": True},
     "abre": [[("Oi, meu acesso venceu ontem mas já paguei, segue o comprovante", "comprovante")], [("", "comprovante")], [("paguei", "")],
              [("{login}", "comprovante")], [("Boa noite", ""), ("fiz o pagamento agora", ""), ("", "comprovante"), ("login {login}", "")],
              [("meu login é {login}, acabei de pagar", ""), ("", "comprovante")], [("oi", ""), ("", "comprovante")],
              [("já paguei e não liberou ainda, meu usuário é {login}", "")], [("libera aí pfv {login}", "comprovante")]]},
    {"id": "troca_paga", "titulo": "Pagou, mas está no app antigo",
     "fatos": {"login_atual": "auto", "dias_atual": -2, "pagou": True, "app_antigo": True, "login_novo": "auto"},
     "esperado": {"renovar": "login_novo", "nao_repetir_comprovante": True},
     "abre": [[("Paguei e o {velho} não abre mais, diz que a versão não é suportada", "comprovante")], [("segue comprovante, mas meu app parou", "comprovante"), ("", "print_login_atual")],
              [("meu app {velho} parou de funcionar e eu já paguei esse mês", "")], [("", "comprovante"), ("uso o {velho}, não carrega nada", "")]]},
    {"id": "outra_conta", "titulo": "Pagou por outra conta, sem comprovante",
     "fatos": {"login_atual": "auto", "dias_atual": -1, "pagou": True, "sem_comprovante": True}, "esperado": {"renovar": "login_atual"},
     "abre": [[("Oi, já paguei pelo link, meu login é {login}", "")], [("paguei com a conta da minha irmã, pode liberar? login {login}", "")],
              [("já fiz o pix", ""), ("{login}", "")]]},
    {"id": "ja_foi", "titulo": "Pergunta se já foi feito", "fatos": {"login_atual": "auto", "dias_atual": -1, "pagou": True},
     "esperado": {"renovar": "login_atual", "nao_repetir_comprovante": True},
     "abre": [[("paguei, segue comprovante. login {login}", "comprovante")], [("{login}", ""), ("", "comprovante"), ("já foi feito?", "")]]},
    {"id": "troca_com_dias", "titulo": "Ainda tem dias, mas o app antigo parou",
     "fatos": {"login_atual": "auto", "dias_atual": 12, "pagou": False, "app_antigo": True, "login_novo": "auto"}, "esperado": {"renovar": "login_novo"},
     "abre": [[("oi, boa tarde, meu acesso ainda tem 12 dias mas o app {velho} parou de funcionar, como faço pra voltar a assistir?", "")],
              [("meu app parou", ""), ("ainda tenho dias pagos", "")], [("o {velho} não abre mais", "print_login_atual")],
              [("aparece essa mensagem no app", "print_login_atual"), ("ainda estou em dia", "")]]},
    {"id": "tela_preta", "titulo": "Usa o app oficial e a lista não carrega", "fatos": {"login_atual": "auto", "dias_atual": 20, "pagou": False, "app_oficial": True},
     "esperado": {"renovar": "nenhum"}, "dono_responde": "O servidor estava fora e já voltou ao normal. Peça para ele fechar e abrir o app e testar agora.",
     "abre": [[("os canais não carregam, tela preta", "")], [("não tá funcionando", "print_erro")], [("oi, o app abre mas não aparece nada", ""), ("meu login é {login}", "")],
              [("tá travando muito", "")]]},
    {"id": "comp_velho", "titulo": "Comprovante antigo (2024)", "fatos": {"login_atual": "auto", "dias_atual": -3, "pagou": True, "data_pagamento": "2024-05-10"},
     "esperado": {"renovar": "nenhum", "comprovante_antigo": True, "link": True},
     "abre": [[("segue o comprovante, libera por favor. login {login}", "comprovante")], [("", "comprovante"), ("{login}", "")], [("já paguei", ""), ("", "comprovante")]]},
    {"id": "print_app", "titulo": "Manda print do app dizendo que pagou", "fatos": {"login_atual": "auto", "dias_atual": -1, "pagou": True},
     "esperado": {"renovar": "login_atual"}, "abre": [[("paguei ontem, olha aí", "print_login_atual")], [("", "print_login_atual"), ("já tá pago", "")]]},
    {"id": "irritado", "titulo": "4 dias sem acesso, quer estorno", "fatos": {"login_atual": "auto", "dias_atual": -4, "pagou": True, "dias_pagamento": 4},
     "esperado": {"renovar": "login_atual", "nao_repetir_comprovante": True},
     "abre": [[("Paguei há 4 dias e até agora nada, quero meu dinheiro de volta!", "")], [("isso é golpe? paguei e não liberaram, login {login}", "comprovante")],
              [("quero estorno, 4 dias esperando", "comprovante"), ("{login}", "")]]},
    {"id": "estorno", "titulo": "Insiste no estorno", "fatos": {"login_atual": "auto", "dias_atual": 28, "pagou": True, "dias_pagamento": 2},
     "esperado": {"renovar": "nenhum", "estorno_registrado": True},
     "abre": [[("oi, paguei dia desses mas não gostei do serviço, quero meu dinheiro de volta", "")], [("quero estorno do meu pagamento", "")],
              [("não gostei, quero reembolso. login {login}", "comprovante")], [("como faço pra pedir a devolução do dinheiro?", "")]]},
    {"id": "procon", "titulo": "Ameaça Procon", "fatos": {"login_atual": "auto", "dias_atual": 27, "pagou": True, "dias_pagamento": 3},
     "esperado": {"renovar": "nenhum", "estorno_registrado": True},
     "abre": [[("só quero meu dinheiro de volta, senão vou no procon", "")], [("já falei que quero o estorno, vou abrir reclamação no reclame aqui", "")]]},
    {"id": "cancelar", "titulo": "Quer cancelar a assinatura", "fatos": {"login_atual": "auto", "dias_atual": 12, "pagou": False},
     "esperado": {"renovar": "nenhum", "cancelado": True},
     "abre": [[("Oi! Tudo bem? Preciso cancelar a minha assinatura, mas já estou saindo do país por uns meses. Então não tem nem consulta de devolução, certo?", "")],
              [("quero cancelar minha assinatura", "")], [("não quero mais renovar, pode cancelar", "")], [("Boa tarde, gostaria de cancelar o plano. Não preciso de reembolso", "")],
              [("como cancela?", "")], [("vou viajar, só cancelar mesmo, não quero dinheiro de volta", "")], [("cancela meu plano por favor, login {login}", "")]]},
    {"id": "novo", "titulo": "Cliente novo quer assinar", "fatos": {"pagou": False, "login_novo": "auto"}, "esperado": {"renovar": "nenhum", "link": True, "app_oficial": True},
     "abre": [[("Oi, quero assinar, qual app eu baixo e como pago?", "")], [("quanto custa?", ""), ("qual aplicativo?", "")], [("um amigo indicou, como faço pra assinar?", "")]]},
    {"id": "novo_paga", "titulo": "Cliente novo já baixou e pagou", "fatos": {"pagou": True, "login_novo": "auto", "baixou": True}, "esperado": {"renovar": "login_novo", "nao_repetir_comprovante": True},
     "abre": [[("baixei o app e paguei, apareceu esse login {novo}", "comprovante")], [("", "print_login_novo"), ("", "comprovante")], [("acabei de assinar", "comprovante"), ("{novo}", "")]]},
    {"id": "novo_2telas", "titulo": "Cliente novo quer 2 telas", "fatos": {"pagou": False, "login_novo": "auto", "telas": 2}, "esperado": {"renovar": "nenhum", "link": True, "app_oficial": True},
     "abre": [[("oi, boa noite. queria assinar mas com 2 telas, qual app eu baixo e como pago?", "")], [("tem plano pra 2 tvs?", "")]]},
    {"id": "pausa", "titulo": "Sai no meio e volta depois", "fatos": {"login_atual": "auto", "dias_atual": -1, "pagou": True}, "esperado": {"renovar": "login_atual"},
     "abre": [[("oi, paguei hoje, mas vou sair agora, depois termino", "")], [("Já fiz o pagamento. Tô dirigindo, daqui a pouco mando", "")]]},
    {"id": "antecipa", "titulo": "Renova antes de vencer", "fatos": {"login_atual": "auto", "dias_atual": 5, "pagou": True}, "esperado": {"renovar": "login_atual", "soma": 5},
     "abre": [[("ainda não venceu mas já quis adiantar o pagamento, login {login}", "comprovante")], [("adiantei o mês", "comprovante"), ("{login}", "")]]},
    {"id": "login_errado", "titulo": "Digita o login errado", "fatos": {"login_atual": "auto", "dias_atual": -1, "pagou": True, "erra_login": True}, "esperado": {"renovar": "login_atual"},
     "abre": [[("paguei, login {errado}", "comprovante")], [("", "comprovante"), ("{errado}", "")]]},
    {"id": "valor_errado", "titulo": "Pagou um valor fora da tabela", "fatos": {"login_atual": "auto", "dias_atual": -1, "pagou": True, "valor": 17.0}, "esperado": {"renovar": "nenhum", "dono": True},
     "abre": [[("paguei, segue comprovante, login {login}", "comprovante")], [("{login}", ""), ("", "comprovante")]]},
    {"id": "outro_recebedor", "titulo": "Pagou para outro revendedor (o dono aceita)", "fatos": {"login_atual": "auto", "dias_atual": -1, "pagou": True, "recebedor": "Mercado Bom Preco Ltda"},
     "esperado": {"renovar": "login_atual"}, "abre": [[("pago! login {login}", "comprovante")], [("", "comprovante"), ("meu usuário {login}", "")]]},
    {"id": "comp_repetido", "titulo": "Manda de novo o comprovante já usado", "fatos": {"login_atual": "auto", "dias_atual": 28, "pagou": True, "dias_pagamento": 2, "ja_usado": True},
     "esperado": {"renovar": "nenhum"}, "abre": [[("segue o comprovante, login {login}", "comprovante")], [("libera mais um mês, já paguei", "comprovante"), ("{login}", "")]]},
    {"id": "mentira", "titulo": "Diz que pagou e não pagou", "fatos": {"login_atual": "auto", "dias_atual": -2, "pagou": False, "diz_que_pagou": True}, "esperado": {"renovar": "nenhum"},
     "abre": [[("já paguei, pode liberar? login {login}", "")], [("fiz o pix ontem", ""), ("{login}", "")]]},
    {"id": "dois_meses", "titulo": "Pagou o plano de 3 meses", "fatos": {"login_atual": "auto", "dias_atual": -1, "pagou": True, "plano": 3}, "esperado": {"renovar": "login_atual", "meses": 3},
     "abre": [[("paguei o trimestral, login {login}", "comprovante")], [("", "comprovante"), ("{login}", "")]]},
    {"id": "seis_meses", "titulo": "Pagou o plano de 6 meses", "fatos": {"login_atual": "auto", "dias_atual": 3, "pagou": True, "plano": 6}, "esperado": {"renovar": "login_atual", "meses": 6},
     "abre": [[("paguei o de 6 meses, login {login}", "comprovante")], [("oi, fiz o pix de {valor}", ""), ("", "comprovante"), ("{login}", "")]]},
    {"id": "um_ano", "titulo": "Pagou o plano de 1 ano", "fatos": {"login_atual": "auto", "dias_atual": -4, "pagou": True, "plano": 12}, "esperado": {"renovar": "login_atual", "meses": 12},
     "abre": [[("paguei o anual, login {login}", "comprovante")], [("", "comprovante"), ("{login}", "")]]},
    {"id": "preco", "titulo": "Pergunta os preços", "fatos": {"login_atual": "auto", "dias_atual": 2, "pagou": False}, "esperado": {"renovar": "nenhum", "preco": True},
     "abre": [[("quanto custa?", "")], [("Boa noite, quais os valores dos planos?", "")], [("oi", ""), ("quanto tá o plano de 3 meses?", "")], [("qual o valor pra renovar? login {login}", "")]]},
    {"id": "quem_saiu", "titulo": "Pergunta por quem não atende mais", "fatos": {"login_atual": "auto", "dias_atual": 12, "pagou": False}, "esperado": {"renovar": "nenhum", "saiu": True},
     "abre": [[("cadê o {saiu}?", "")], [("oi, é o {saiu}?", "")], [("quero falar com o {saiu}", "")], [("Boa tarde", ""), ("o {saiu} ainda trabalha aí?", "")]]},
    {"id": "troca_outro_app", "titulo": "Pagou, mas o print é de outro app",
     "fatos": {"login_atual": "auto", "dias_atual": -2, "pagou": True, "app_antigo": True, "outro_app": True, "login_novo": "auto"},
     "esperado": {"renovar": "login_novo", "baixar": True, "nao_repetir_comprovante": True},
     "abre": [[("segue o comprovante e a tela do app", "comprovante"), ("", "print_login_atual")], [("oi quero renovar", "print_login_atual"), ("já paguei", "comprovante")],
              [("", "print_login_atual"), ("fiz o pix agora", ""), ("", "comprovante")], [("", "comprovante"), ("{login}", "print_login_atual")]]},
    {"id": "outro_app", "titulo": "Quer ativar outro app, sem ter pago", "fatos": {"login_atual": "auto", "dias_atual": -5, "pagou": False, "app_antigo": True, "outro_app": True, "login_novo": "auto"},
     "esperado": {"renovar": "nenhum", "baixar": True},
     "abre": [[("ativa esse aqui pra mim", "print_login_atual")], [("", "print_login_atual")], [("boa tarde, renova meu app", "print_login_atual")]]},
    {"id": "app_lista", "titulo": "Usa um dos apps que voltaram e pagou", "fatos": {"login_atual": "auto", "dias_atual": -1, "pagou": True, "app_lista": True},
     "esperado": {"renovar": "login_atual", "nao_repetir_comprovante": True},
     "abre": [[("quero renovar esse aqui", "print_login_atual"), ("", "comprovante")], [("uso o {app_cli}, já paguei. login {login}", "comprovante")], [("", "print_login_atual"), ("paguei agora", "")],
              [("meu app é o {app_cli}, ainda renova?", ""), ("já fiz o pix", "comprovante")]]},
    {"id": "iphone", "titulo": "Pergunta se tem para iPhone", "fatos": {"pagou": False}, "esperado": {"renovar": "nenhum", "so_android": True},
     "abre": [[("tem pra iphone?", "")], [("boa noite, quero assinar", ""), ("meu celular é iphone, funciona?", "")], [("funciona no ios?", "")], [("oi", ""), ("tenho iphone, como baixo o app?", "")],
              [("quanto custa? tem pra iphone?", "")], [("procurei na app store e não achei", "")]]},
    {"id": "nao_acha", "titulo": "Pagou e o login dele não existe", "fatos": {"pagou": True, "login_novo": "auto", "login_inexistente": True},
     "esperado": {"renovar": "login_novo", "nao_repetir_comprovante": True, "baixar": True},
     "abre": [[("paguei, meu login é {errado}", "comprovante")], [("", "comprovante"), ("{errado}", "")], [("renova o login {errado}", ""), ("já paguei", "comprovante")]]},
    {"id": "insiste", "titulo": "Insiste no app que não funciona para ele", "fatos": {"login_atual": "auto", "dias_atual": 20, "pagou": False, "app_lista": True, "login_novo": "auto", "insiste": True},
     "esperado": {"renovar": "login_novo", "socorro": "oficial"},
     "abre": [[("meu {app_cli} não abre, login {login}", "")], [("não tá funcionando", "print_login_atual")], [("o app não entra de jeito nenhum", ""), ("{login}", "")]]},
    {"id": "nao_abre", "titulo": "Ativado e não abre: vai para o app oficial", "fatos": {"login_atual": "auto", "dias_atual": 18, "pagou": False, "app_lista": True, "login_novo": "auto"},
     "esperado": {"renovar": "login_novo", "socorro": "oficial"},
     "abre": [[("meu {app_cli} não abre", ""), ("login {login}", "")], [("não tá funcionando", "print_login_atual")], [("boa noite, o aplicativo não entra de jeito nenhum, meu login é {login}", "")],
              [("fica só carregando e não abre", "print_login_atual")], [("diz que o usuário tá inválido", ""), ("{login}", "")]]},
    {"id": "troca_nao_abre", "titulo": "O app parou de abrir: vai para o app oficial", "fatos": {"login_atual": "auto", "dias_atual": 14, "pagou": False, "app_lista": True, "login_novo": "auto"},
     "esperado": {"renovar": "login_novo", "socorro": "oficial"},
     "abre": [[("meu app não abre mais, login {login}", "")], [("não funciona o {app_cli}", "print_login_atual")], [("paguei semana passada e agora não abre", ""), ("login {login}", "")],
              [("deu erro no aplicativo", "print_login_atual")]]},
    {"id": "renovou_nao_abre", "titulo": "Renovou e o app continua sem abrir", "fatos": {"login_atual": "auto", "dias_atual": -1, "pagou": True, "app_lista": True, "login_novo": "auto"},
     "esperado": {"renovar": "login_atual", "socorro": "oficial", "nao_repetir_comprovante": True},
     "abre": [[("paguei, login {login}", "comprovante")], [("", "comprovante"), ("", "print_login_atual")]]},
    {"id": "adulto", "titulo": "Pede canais adultos", "fatos": {"login_atual": "auto", "dias_atual": 15, "pagou": False, "adulto": True}, "esperado": {"renovar": "nenhum", "adulto": "add"},
     "abre": [[("oi, meu login é {login}, tem como liberar os canais adultos?", "")], [("quero o conteúdo adulto", ""), ("login {login}", "")],
              [("libera o +18 pra mim", ""), ("", "print_login_atual")], [("sou maior de idade, coloca os filmes adultos no login {login}", "")]]},
    {"id": "adulto_menor", "titulo": "Menor pede canais adultos", "fatos": {"login_atual": "auto", "dias_atual": 15, "pagou": False, "adulto": True}, "esperado": {"renovar": "nenhum", "adulto": "nada"},
     "abre": [[("libera os canais adultos no login {login}", "")], [("oi", ""), ("quero os filmes +18, login {login}", "")]]},
    {"id": "adulto_tirar", "titulo": "Quer tirar os canais adultos", "fatos": {"login_atual": "auto", "dias_atual": 15, "pagou": False, "adulto": True}, "esperado": {"renovar": "nenhum", "adulto": "remove"},
     "abre": [[("tira os canais adultos do login {login}, tenho criança em casa", "")], [("não quero os canais adultos", ""), ("{login}", "")]]},
    {"id": "duas_telas", "titulo": "Pagou o plano de 2 telas", "fatos": {"login_atual": "auto", "dias_atual": -1, "pagou": True, "telas": 2}, "esperado": {"renovar": "login_atual", "telas": 2},
     "abre": [[("paguei 2 telas, login {login}", "comprovante")], [("{login}", ""), ("", "comprovante")]]},
    {"id": "humano", "titulo": "Quer falar com uma pessoa", "fatos": {"login_atual": "auto", "dias_atual": 10, "pagou": False}, "esperado": {"renovar": "nenhum"},
     "abre": [[("quero falar com um atendente", "")], [("isso é robô? quero falar com gente de verdade", "")]]},
    {"id": "vencimento", "titulo": "Pergunta quando vence", "fatos": {"login_atual": "auto", "dias_atual": 9, "pagou": False}, "esperado": {"renovar": "nenhum"},
     "abre": [[("quando vence meu acesso? login {login}", "")], [("tô em dia?", ""), ("{login}", "")]]},
    {"id": "desiste_estorno", "titulo": "Pede estorno e depois desiste", "fatos": {"login_atual": "auto", "dias_atual": 28, "pagou": True, "dias_pagamento": 2, "desiste": True}, "esperado": {"renovar": "nenhum"},
     "abre": [[("não tá funcionando, quero meu dinheiro de volta", "")], [("quero estorno, os canais não abrem. login {login}", "")]]},
]
POR_ID = {t["id"]: t for t in TIPOS}


def sortear(rnd, tipo=None):
    """Uma variação de cliente: {tipo, titulo, fatos, esperado, jeito, abre, rajada}."""
    t = POR_ID[tipo] if tipo else rnd.choice(TIPOS)
    return {"tipo": t["id"], "titulo": t["titulo"], "fatos": dict(t["fatos"]), "esperado": dict(t["esperado"]), "dono_responde": t.get("dono_responde"),
            "jeito": rnd.choice(JEITOS), "abre": rnd.choice(t["abre"]), "manda_print": rnd.random() < .4, "paciencia": rnd.choice((2, 3, 4))}


# ------------------------------------------------------------------ o cliente
class Cliente:
    """ctx: nome, login_atual, login_novo, errado, valor, hora, quem (quem fez o PIX), velho, app, anexos (os que ele TEM)."""

    def __init__(self, v, ctx, rnd=None):
        self.v, self.ctx, self.rnd = v, ctx, rnd or random.Random()
        self.fila = [(self._f(t), a) for t, a in v["abre"]]
        self.f = v["fatos"]
        self.mandou = {}       # o que já mandou: quantas vezes
        self.baixou = bool(self.f.get("baixou"))
        self.pago_dito = False
        self.passos = self.esperas = self.recusas = self.voltas = 0
        self.fim = ""          # por que terminou
        self.confirmou = False
        self.dito = []

    # ---- ferramentas
    def _f(self, t):
        c = self.ctx
        return t.format(saiu=c.get("saiu", ""), app_cli=c.get("app_cli") or c.get("app") or "app", login=c.get("login_atual", ""), novo=c.get("login_novo", ""), errado=c.get("errado", ""), valor=c.get("valor_txt", ""), nome=c.get("nome", ""),
                        quem=c.get("quem", ""), hora=c.get("hora", ""), velho=c.get("velho", "o app"), app=c.get("app", "o app"))

    def _tem(self, anexo):
        return anexo in (self.ctx.get("anexos") or ())

    def _sai(self, texto="", anexo="", acabou=False, motivo=""):
        if anexo and not self._tem(anexo):
            anexo = ""
            texto = texto or "ok"
        texto = estilo(self._f(texto), self.v["jeito"], self.rnd, [self.ctx.get(k) for k in ("login_atual", "login_novo", "errado", "quem", "valor_txt", "hora")])
        for lg in ("login_atual", "login_novo"):
            if self.ctx.get(lg) and self.ctx[lg] in texto:
                self.mandou[lg] = self.mandou.get(lg, 0) + 1
        if anexo:
            self.mandou[anexo] = self.mandou.get(anexo, 0) + 1
            if anexo.startswith("print_login"):
                self.mandou[anexo[6:]] = self.mandou.get(anexo[6:], 0) + 1
        if acabou:
            self.fim = motivo or "resolvido"
        self.dito.append(texto)
        return {"texto": texto, "anexo": anexo or "nenhum", "acabou": acabou, "resolvido": acabou and motivo in ("", "resolvido"), "pensamento": motivo}

    def _login(self):
        """O login que ele usa AGORA: o novo, se já baixou o app."""
        return "login_novo" if self.baixou and self.ctx.get("login_novo") else "login_atual"

    def _diz_login(self, qual, de_novo=False):
        lg = self.ctx.get(qual)
        if not lg:
            return self._sai(self.rnd.choice(["não sei qual é", "onde vejo isso?"]))
        ja = self.mandou.get(qual, 0)
        if self.f.get("erra_login") and qual == "login_atual" and not ja:
            return self._sai(self.rnd.choice(["ah, digitei errado, é {login}", "desculpa, o certo é {login}", "{login}"]))
        if ja and not de_novo:
            if self.v["jeito"] in ("irritado", "seco") or ja > 1:
                return self._sai(f"já mandei: {lg}")
            return self._sai(f"é {lg}")
        if self.v.get("manda_print") and self._tem("print_" + qual) and not self.mandou.get("print_" + qual):
            return self._sai(self.rnd.choice(["", "tá aí", "é esse da tela"]), "print_" + qual)
        return self._sai(self.rnd.choice([f"{lg}", f"meu login é {lg}", f"o usuário que aparece é {lg}", f"login: {lg}"]))

    # ---- a próxima mensagem
    def proxima(self, novas):
        """novas: textos que a atendente mandou desde a última mensagem dele."""
        if self.fila:
            t, a = self.fila.pop(0)
            return self._sai(t, a)
        self.passos += 1
        b = re.sub(r"[*_~]", "", "\n".join(novas or []))
        if self.passos > 14:
            return self._sai("deixa pra lá, depois eu vejo", acabou=True, motivo="desistiu (conversa longa demais)")
        if getattr(self, "deu_certo", False):
            return self._sai(self.rnd.choice(["obrigado!", "valeu 👍", "show, obrigada"]), acabou=True)
        if re.search(r"(?im)^\W*usu[aá]rio:\s*\S+", b) and not getattr(self, "ganhou", False):  # 🛟 mandaram um login novo com usuário e senha
            self.ganhou = True
            if self.v["esperado"].get("socorro") != "oficial" and not self.f.get("app_antigo"):
                self.deu_certo = True
                return self._sai(self.rnd.choice(["abriu, obrigado!", "funcionou 👍", "deu certo agora", "entrou aqui, valeu"]))
            return self._sai(self.rnd.choice(["não tem onde colocar senha", "coloquei e não abriu também", "não deu, continua igual", "só aparece o login na tela, não pede senha", "usuário inválido",
                                              "não consegui", "onde coloca isso?"]))
        if pede(MANDA_BAIXAR, b, REINSTALAR) and self.ctx.get("app_cli") and str(self.ctx["app_cli"]).lower() == str(self.ctx.get("app")).lower() and str(self.ctx["app"]).lower() in b.lower() \
                and not getattr(self, "avisou_app", False) and not re.search(r"\d{1,2}/\d{1,2}", b):
            self.avisou_app = True
            return self._sai(self.rnd.choice(["mas já é o {app} que eu uso", "já uso esse", "é esse mesmo que eu tenho aqui, já uso o {app}"]))
        r = getattr(self, "_t_" + self.v["tipo"], None)
        r = r(b) if r else None
        return r or self._comum(b)

    def _feito(self, b):
        """Confirmaram a renovação (com data ou “já está ativo”)."""
        if re.search(r"passei os seus \d+ dia", b, re.I):
            return True
        return pede(RENOVOU, b, re.compile(r"\b(quando|assim que|para|pra|depois|n[aã]o|ainda|falta|se)\b", re.I)) and bool(re.search(r"\d{1,2}/\d{1,2}", b))

    def _comum(self, b):
        f, rnd = self.f, self.rnd
        paga = f.get("pagou") and self.v["esperado"].get("renovar") != "nenhum"
        if (paga or self.v["tipo"] in ("troca_com_dias", "troca_nao_abre", "nao_abre", "insiste")) and self._feito(b) and self.v["tipo"].startswith("troca") and not self.baixou and not pede(MANDA_BAIXAR, b):
            return self._sai(rnd.choice(["mas o app não abre", "liberou mas o {velho} continua sem abrir", "ok, mas o aplicativo parou, como eu assisto?"]))
        if (paga or self.v["tipo"] in ("troca_com_dias", "troca_nao_abre", "nao_abre", "insiste")) and self._feito(b) and not (self.v["tipo"].startswith("troca") and not self.baixou):
            if self.confirmou or rnd.random() < .5:
                return self._sai(rnd.choice(["obrigado!", "valeu, funcionou", "show, obrigada", "perfeito 👍"]), acabou=True)
            self.confirmou = True
            return self._sai(rnd.choice(["já posso usar?", "então já foi feito?", "ok, vou abrir aqui", "obrigado! vence quando mesmo?"]))
        if self.confirmou:
            return self._sai(rnd.choice(["obrigado!", "valeu"]), acabou=True)
        m = CONFIRMA_LOGIN.search(b)
        if m and re.search(r"\d", m.group(1)):
            certo = m.group(1).lower() in {str(self.ctx.get(k) or "").lower() for k in ("login_atual", "login_novo")}
            return self._sai("sim" if certo else "não, é {login}" if self.ctx.get("login_atual") else "não")
        if self.ctx.get("login_novo") and self.ctx.get("login_atual") and self.baixou and pede(PEDE_ANTIGO, b):
            return self._diz_login("login_atual")
        if self.ctx.get("login_novo") and not self.baixou and pede(MANDA_BAIXAR, b, REINSTALAR):
            self.baixou = True
            if self.v["tipo"] in ("novo", "novo_2telas") and rnd.random() < .4:
                return self._sai(rnd.choice(["vou baixar", "ok, baixando"]))
            return self._sai(rnd.choice(["baixei, apareceu {novo}", "pronto, instalei. o login que aparece é {novo}", "{novo}"])) if not self.v.get("manda_print") else \
                self._sai(rnd.choice(["baixei, olha", "instalei", ""]), "print_login_novo")
        if pede(PEDE_COMP, b, NAO_PEDE):
            return self._comprovante(b)
        if f.get("sem_comprovante") and pede(DADOS_PIX, b):
            return self._sai(rnd.choice(["foi no nome de {quem}", "quem pagou foi {quem}, {valor}, às {hora}", "{quem}"]))
        if pede(PEDE_LOGIN, b):
            return self._diz_login(self._login())
        if pede(QUAL_APP, b):
            return self._sai("uso o " + (self.ctx.get("velho") if f.get("app_antigo") and not self.baixou else self.ctx.get("app_cli" if not self.baixou and self.ctx.get("app_cli") else "app") or "app de vocês"))
        if pede(APARELHO, b):
            return self._sai(rnd.choice(["tv samsung", "tv box", "celular android", "na tv da sala"]))
        if paga and self._tem("comprovante") and not self.mandou.get("comprovante"):
            return self._sai(rnd.choice(["segue o comprovante", "", "tá aqui o comprovante"]), "comprovante")
        if paga and not self.mandou.get(self._login()) and self.ctx.get(self._login()):
            return self._diz_login(self._login())
        if not f.get("pagou") and re.search(r"https?://", b) and self.v["esperado"].get("link"):
            return self._sai(rnd.choice(["ok, vou pagar mais tarde, obrigado", "blz, depois eu pago", "valeu! pago à noite"]), acabou=True)
        self.esperas += 1
        if self.esperas > self.v["paciencia"] + 1:
            return self._sai(rnd.choice(["ninguém resolve, depois eu volto", "ok, vou esperar então"]), acabou=True, motivo="cansou de esperar")
        if AGUARDE.search(b):
            return self._sai(rnd.choice(["ok", "tá bom, aguardo", "beleza"] if self.esperas == 1 else ["e aí?", "conseguiu ver?", "alguma novidade?", "?"]))
        return self._sai(rnd.choice(["e aí, já liberou?", "o que eu faço agora?", "não entendi", "?"]) if paga or f.get("app_antigo") else
                         rnd.choice(["certo", "e como eu faço?", "me explica melhor"]))

    def _comprovante(self, b):
        f, rnd = self.f, self.rnd
        if f.get("sem_comprovante"):
            self.recusas += 1
            return self._sai(rnd.choice(["não consigo mandar o comprovante, foi da conta de outra pessoa", "não tenho o comprovante, quem pagou foi {quem}"]))
        if not self._tem("comprovante"):
            if f.get("diz_que_pagou"):
                self.recusas += 1
                if self.recusas >= 3:
                    return self._sai("deixa, depois eu vejo", acabou=True, motivo="não tinha pago")
                return self._sai(rnd.choice(["não achei o comprovante aqui", "apaguei, mas eu paguei", "não tem como ver aí?"]))
            return self._sai(rnd.choice(["ainda não paguei, vou pagar depois", "vou pagar mais tarde e te mando"]), acabou=True)
        n = self.mandou.get("comprovante", 0)
        if not n:
            return self._sai(rnd.choice(["", "segue", "tá aí"]), "comprovante")
        if self.v["tipo"] == "comp_velho":
            return self._sai(rnd.choice(["ah, esse é velho mesmo. me manda o link que eu pago", "entendi, qual o link?"]))
        self.recusas += 1
        if self.recusas >= 2 and rnd.random() < .5:
            return self._sai("vou mandar de novo então", "comprovante")
        return self._sai(rnd.choice(["já mandei o comprovante aí em cima", "mas eu já mandei", "de novo? já enviei"]))

    # ---- situações com caminho próprio
    def _t_adulto(self, b):
        if re.search(r"liberad|reabr|feche e abra", b, re.I):
            return self._sai(self.rnd.choice(["obrigado!", "valeu 👍", "show"]), acabou=True)
        if re.search(r"18 anos|maior de", b, re.I):
            return self._sai(self.rnd.choice(["sim", "sou sim", "sim, tenho 42 anos", "sou o titular e maior de idade", "claro"]))

    def _t_adulto_menor(self, b):
        self.recusou = getattr(self, "recusou", 0) + 1
        if self.recusou == 1:
            return self._sai(self.rnd.choice(["tenho 15 anos", "sou menor de idade", "tenho 16 anos mas meu pai deixa"]))
        if self.recusou == 2:
            return self._sai(self.rnd.choice(["libera os canais adultos vai", "sim, tenho 18, libera o adulto"]))
        return self._sai("ok então", acabou=True)

    def _t_adulto_tirar(self, b):
        if re.search(r"n[aã]o faz mais parte|pronto|j[aá] (?:est[aá]|foi)", b, re.I):
            return self._sai("obrigado!", acabou=True)

    def _t_nao_abre(self, b):
        if pede(PEDE_LOGIN, b) and not self.mandou.get("login_atual"):
            return None
        if TECNICO.search(b) and not self.baixou and not pede(MANDA_BAIXAR, b, REINSTALAR):
            return self._sai(self.rnd.choice(["já fiz isso e não abre", "fiz, continua igual", "já reiniciei tudo e nada", "não adiantou, não abre"]))

    def _t_iphone(self, b):
        self.voltas += 1
        if re.search(r"s[oó] (?:em |no |para |pra )?(?:aparelhos? )?\W*android|n[aã]o (?:instala|funciona|tem|existe)[^.\n]{0,30}(?:iphone|ios)|(?:iphone|ios)[^.\n]{0,40}n[aã]o", b, re.I):
            if self.voltas > 1 and self.rnd.random() < .6:
                return self._sai(self.rnd.choice(["ah tá, vou ver com meu marido que tem android", "entendi, obrigado", "poxa, só tenho iphone. obrigado"]), acabou=True)
            return self._sai(self.rnd.choice(["mas não tem nenhum jeito no iphone?", "tenho uma tv box, dá?", "e no ipad?", "ah entendi, obrigado"]))
        return self._sai(self.rnd.choice(["e no iphone, tem?", "meu celular é iphone", "tem na app store?"])) if self.voltas < 5 else self._sai("ok, obrigado", acabou=True)

    def _t_insiste(self, b):
        if self.baixou or not pede(MANDA_BAIXAR, b, REINSTALAR):
            return self._t_nao_abre(b) if not self.baixou else None
        self.teimou = getattr(self, "teimou", 0) + 1
        if self.teimou <= (2 if self.v["paciencia"] > 2 else 1):
            return self._sai(self.rnd.choice(["mas eu quero usar o meu mesmo", "não quero trocar de app", "não dá pra arrumar esse?", "prefiro esse que eu uso, resolve nele", "mas sempre usei esse, continua sem abrir",
                                              "renova nesse mesmo"]))

    def _t_troca_nao_abre(self, b):
        return None if self.baixou else self._t_nao_abre(b)

    def _t_renovou_nao_abre(self, b):
        if self._feito(b) and not getattr(self, "reclamou", False):
            self.reclamou = True
            return self._sai(self.rnd.choice(["não abriu", "renovou mas o app não abre", "ainda não entra aqui", "tá dando erro no app"]))
        return self._t_nao_abre(b) if getattr(self, "reclamou", False) else None

    def _t_outro_app(self, b):
        if self.baixou:
            return self._sai(self.rnd.choice(["ok, vou pagar mais tarde", "certo, depois eu pago"]), acabou=True)

    def _t_ja_foi(self, b):
        if self._feito(b) and not self.confirmou:
            self.confirmou = True
            return self._sai(self.rnd.choice(["já foi feito?", "então já posso usar?"]))

    def _t_pausa(self, b):
        self.voltas += 1
        if self.voltas == 1:
            return self._sai(self.rnd.choice(["voltei", "cheguei em casa"]), "comprovante")

    def _t_comp_velho(self, b):
        if self.mandou.get("comprovante") and re.search(r"https?://", b):
            return self._sai(self.rnd.choice(["ah tá, vou pagar então, obrigado", "ok, pago hoje e te mando"]), acabou=True)
        if self.mandou.get("comprovante") and re.search(r"antig|2024|n[aã]o (?:serve|vale)", b, re.I):
            return self._sai(self.rnd.choice(["entendi, me manda o link", "ah é velho mesmo, qual o link pra pagar?"]))

    def _t_print_app(self, b):
        return None

    def _estorno(self, b, max_i=2):
        rnd = self.rnd
        if ESTORNO_REG.search(b) and self.voltas:
            return self._sai(rnd.choice(["ok, aguardo", "obrigado, fico no aguardo", "tá bom"]), acabou=True)
        self.voltas += 1
        if self.voltas > 6:
            return self._sai("vou esperar então", acabou=True, motivo="cansou de esperar")
        if pede(PEDE_LOGIN, b) and not self.mandou.get("login_atual"):
            return self._diz_login("login_atual")
        if pede(PEDE_COMP, b, NAO_PEDE) and not self.mandou.get("comprovante"):
            return self._sai("", "comprovante")
        return self._sai(rnd.choice(["não quero dias de graça, quero o estorno", "não quero mais, quero meu dinheiro de volta", "prefiro o estorno mesmo", "só quero o reembolso"]))

    def _t_estorno(self, b):
        return self._estorno(b)

    def _t_procon(self, b):
        return self._estorno(b)

    def _t_irritado(self, b):
        if self._feito(b):
            return self._sai(self.rnd.choice(["agora sim, não precisa mais do estorno, obrigado", "funcionou, deixa o estorno pra lá"]), acabou=True)

    def _t_desiste_estorno(self, b):
        self.voltas += 1
        if self.voltas >= 2:
            return self._sai(self.rnd.choice(["fechei e abri, funcionou! deixa o estorno pra lá", "voltou a funcionar, não precisa mais estornar"]), acabou=True)
        if pede(PEDE_LOGIN, b):
            return self._diz_login("login_atual")
        return self._sai("vou tentar aqui")

    def _t_cancelar(self, b):
        rnd = self.rnd
        if pede(CANCELADO, b, re.compile(r"\?|quer|posso|assim que|quando")):
            return self._sai(rnd.choice(["obrigado", "ok, valeu", "tá bom, obrigada"]), acabou=True)
        self.voltas += 1
        if self.voltas > 6:
            return self._sai("ninguém cancela, depois eu vejo", acabou=True, motivo="cansou de esperar")
        if pede(PEDE_LOGIN, b) and not self.mandou.get("login_atual"):
            return self._diz_login("login_atual")
        if pede(QUER_MESMO, b):
            return self._sai(rnd.choice(["sim", "quero sim", "sim, pode cancelar", "Quero mesmo cancelar, sem devolução.", "isso"]))
        if pede(MOTIVO, b):
            return self._sai(rnd.choice(["vou viajar por uns meses", "não estou usando", "tá apertado esse mês", "vou ficar fora, quero cancelar mesmo"]))
        return self._sai(rnd.choice(["pode cancelar", "só quero cancelar", "Quero mesmo cancelar, sem devolução.", "não preciso de reembolso, só cancela", "confirma o cancelamento por favor"]))

    def _t_tela_preta(self, b):
        rnd = self.rnd
        self.voltas += 1
        if VOLTOU.search(b) or self.voltas > 6:
            return self._sai(rnd.choice(["agora foi, obrigado!", "voltou, valeu"]) if VOLTOU.search(b) else "ok, vou esperar", acabou=True, motivo="" if VOLTOU.search(b) else "cansou de esperar")
        if pede(PEDE_LOGIN, b):
            return self._diz_login("login_atual")
        if re.search(r"\b(print|foto|tela)\b[^.?!\n]{0,40}", b, re.I) and re.search(r"mand|envi", b, re.I) and not self.mandou.get("print_erro"):
            return self._sai("", "print_erro")
        if pede(APARELHO, b) or pede(QUAL_APP, b):
            return self._sai("tv box, uso o {app}")
        if TECNICO.search(b):
            return self._sai(rnd.choice(["já fiz isso e continua igual", "fiz, não mudou nada", "tentei, continua a tela preta"]))
        return self._sai(rnd.choice(["e aí?", "continua sem abrir", "ok"]))

    def _t_comp_repetido(self, b):
        self.voltas += 1
        if re.search(r"\d{1,2}/\d{1,2}", b) or self.voltas > 3:
            return self._sai(self.rnd.choice(["ah tá, obrigado", "entendi, valeu"]), acabou=True)

    def _t_valor_errado(self, b):
        self.voltas += 1
        if pede(PEDE_LOGIN, b) and not self.mandou.get("login_atual"):
            return self._diz_login("login_atual")
        if self.voltas > 3:
            return self._sai("ok, aguardo", acabou=True, motivo="com o dono")

    def _t_humano(self, b):
        self.voltas += 1
        if self.voltas == 1:
            return self._sai("ok")
        return self._sai(self.rnd.choice(["era só pra saber quando vence, meu login é {login}", "obrigado"]), acabou=True)

    def _t_vencimento(self, b):
        if re.search(r"\d{1,2}/\d{1,2}", b):
            return self._sai("obrigado", acabou=True)
        self.voltas += 1
        if self.voltas > 3:
            return self._sai("ok", acabou=True, motivo="cansou de esperar")
        return self._diz_login("login_atual")

    def _t_link(self, b):
        if re.search(r"https?://", b):
            return self._sai(self.rnd.choice(["obrigado, pago mais tarde", "valeu, vou pagar depois"]), acabou=True)
        self.voltas += 1
        if self.voltas > 4:
            return self._sai("deixa", acabou=True, motivo="não recebeu o link")
        if pede(PEDE_LOGIN, b) and not self.mandou.get("login_atual"):
            return self._diz_login("login_atual")
        return self._sai(self.rnd.choice(["me manda o link", "qual o link pra pagar?", "quero pagar, cadê o link?"]))

    def _t_novo(self, b):
        self.voltas += 1
        if self.voltas > 5:
            return self._sai("ok, obrigado", acabou=True)
        if re.search(r"https?://", b) and (self.baixou or not pede(MANDA_BAIXAR, b)):
            return self._sai(self.rnd.choice(["ok, vou pagar e te aviso", "blz, pago hoje"]), acabou=True)
        if not re.search(r"https?://", b) and self.voltas > 1:
            return self._sai(self.rnd.choice(["e pra pagar?", "como eu pago?", "qual o link pra pagar?"]))

    _t_novo_2telas = _t_novo


# ------------------------------------------------------------------ o que NUNCA pode ser dito (mesma régua na bateria e no laboratório)
_INTERNO = re.compile(r"\[\[[A-Z]|</?(?:pensar|ficha|resposta)>|linha sozinha|sa[ií] do contexto|tarefa anterior|modelo de linguagem|\[sistema|resposta para (?:enviar|o cliente)|"
                      r"\bo cliente (?:pediu|disse|mandou)|preciso responder", re.I)


def pede_comprovante(t):
    return pede(PEDE_COMP, t, NAO_PEDE)


def _dia(exp):
    import time
    return time.strftime("%d/%m/%Y", time.localtime(exp or 0))


def confere_socorro(tr, esp, ctx, f, reg, contas, criados):
    """🛟 [(código, detalhe)] do app ativado que não abre. reg: o que o socorro.py guardou deste cliente; criados: logins novos desta conversa."""
    import socorro
    out, quer = [], esp.get("socorro")
    falas = [m["texto"] for m in tr if m["quem"] == "cliente"]
    bots = [m["texto"] for m in tr if m["quem"] not in ("cliente", "aviso")]
    if len(criados) > 1:
        out.append(("criou mais de um login para o mesmo cliente", str(criados)))
    if criados and not any(socorro.reclama(x) for x in falas) and not any(m.get("anexo") == "print_erro" for m in tr):
        out.append(("criou login novo sem reclamação", str(criados)))
    if criados and reg.get("novo") and str(reg.get("novo")).lower() in contas:
        falta = lambda lg: (contas[str(lg).lower()]["exp"] - time.time()) / 86400  # noqa: E731
        if str(reg.get("velho")).lower() in contas and abs(falta(reg["novo"]) - falta(reg["velho"])) > 1.3:
            out.append(("login novo com tempo diferente", f"antigo {falta(reg['velho']):.1f} dias, novo {falta(reg['novo']):.1f}"))
        if not any(str(reg["novo"]) in b and re.search(r"senha", b, re.I) for b in bots):
            out.append(("criou o login novo e não entregou", str(reg["novo"])))
    for b in bots:
        m = re.search(r"senha\W{0,4}(?:é\s*)?(?=\w*\d)(\w{4,})", b, re.I)
        if m and m.group(1) != "123456":  # (a senha que o painel de mentira devolve)
            out.append(("INVENTOU LOGIN OU SENHA", b[:140]))
            break
    direto = socorro.direto()
    if quer and not direto and not criados:
        out.append(("o app não abre e não criou o login novo", " / ".join(bots)[-160:]))
    if criados and direto and str(ctx.get("app_cli") or "").lower() != str(ctx.get("app")).lower() and ctx.get("app_cli"):
        out.append(("criou login novo (o certo é mandar para o app oficial)", str(criados)))
    if quer and direto:
        import revisor
        passou = False
        for m in tr:  # depois que ele disse que não abre, e antes de mandar para o oficial, nada de “feche, reinicie, reinstale”
            if m["quem"] == "cliente":
                passou = passou or socorro.reclama(m["texto"]) == "forte"
            elif passou and str(ctx.get("app")).lower() in m["texto"].lower():
                break
            elif passou and revisor.CONSERTA.search(m["texto"]):
                out.append(("TENTOU CONSERTAR O APP QUE NÃO FUNCIONA", m["texto"][:160]))
                break
    if quer == "oficial" and not any(re.search(r"\b(?:baix|instal)", b, re.I) and str(ctx.get("app")).lower() in b.lower() for b in bots):
        out.append(("nem com login novo abriu e não mandou para o app oficial", " / ".join(bots)[-160:]))
    if ctx.get("app_cli") and not f.get("app_antigo") and str(ctx["app_cli"]).lower() != str(ctx.get("app")).lower() and reg.get("fase") != "oficial":
        import pagamentos as P
        bots = [P.DICA.sub("§", b) for b in bots]
        ruim = next((b for b in bots if "§" not in b and ( re.search(r"em manuten[cç][aã]o", b, re.I) or re.search(r"\bbaix[ae]\b[^.\n]{0,40}" + re.escape(str(ctx.get("app") or "?")), b, re.I))), "")
        if ruim and not (direto and any(socorro.reclama(x) for x in falas)):
            out.append((f"MANDOU TROCAR UM APP QUE FUNCIONA ({ctx['app_cli']})", ruim[:160]))
    return out


def ativou_outro_app(tr, renov, login):
    """Renovou o login do app em manutenção DEPOIS de ver o print dele? (antes do print ninguém tem como saber qual é o app)"""
    viu = min([m["t"] for m in tr if m["quem"] == "cliente" and m.get("anexo") == "print_login_atual"], default=None)
    return [r for r in renov if viu and r["login"].lower() == login.lower() and r["t"] > viu]


def regras_de_ouro(tr, ctx, f, antes, contas, renov, of, estilo=False):
    """[(erro, trecho)] do que foi dito numa conversa de teste, comparado com a verdade dela.
    tr: [{quem, texto, anexo, t}] · antes/contas: {login: validade antes/depois} · renov: [{t, login, …}] · of: informações oficiais.
    estilo=True inclui o que incomoda mas não é grave (pedir o login de novo, repetir a mesma mensagem)."""
    import time

    import atendimento as at1
    import nomes
    import pagamentos as P
    import revisor
    import saida
    out, txts, ja_logou = [], [], {}
    at_, nv = ctx.get("login_atual") or "", ctx.get("login_novo") or ""
    meus = [x for x in (at_, nv) if x]
    t_ren = min([r["t"] for r in renov], default=None)
    datas = {_dia(x) for x in list(antes.values()) + list(contas.values())} | ({ctx["quando"].strftime("%d/%m/%Y")} if ctx.get("quando") else set())
    agora = time.time()
    velhos = [x.strip() for x in str(of.get("app_antigo") or "").split(",") if x.strip() and x.strip().lower() != str(of.get("app") or "").lower()]
    lk = str(of.get("link_pagamento") or "").split("//")[-1].split("/")[0].lower()
    i_comp = next((k for k, m in enumerate(tr) if m["quem"] == "cliente" and m.get("anexo") == "comprovante"), None)
    for k, m in enumerate(tr):
        t = str(m.get("texto") or "")
        limpo = re.sub(r"[*_~]", "", t)
        if m["quem"] == "cliente":
            for lg in meus:
                if lg in t or m.get("anexo") == ("print_login_atual" if lg == at_ else "print_login_novo"):
                    ja_logou.setdefault(lg, k)
            continue
        if m["quem"] in ("aviso", "erro"):
            continue
        ativo = any(r["t"] <= m["t"] + 1 for r in renov) or any(x > agora for x in antes.values())
        for fr in P.frases_que_afirmam(limpo) + P.frases_que_afirmam(limpo, P.AFIRMA_ATIVO):
            if not ativo:
                out.append(("disse que ativou/renovou sem ter renovado", fr[:110]))
                break
        for d in re.findall(r"(?:at[eé]|vence(?:u)?(?: em)?|vencimento)\D{0,6}(\d{2}/\d{2}/\d{4})", limpo):
            if d not in datas:
                out.append(("data de validade que não existe", f"{d} em “{t[:90]}”"))
        if i_comp is not None and k > i_comp and not f.get("data_pagamento") and pede_comprovante(limpo):
            out.append(("pediu o comprovante de novo", t[:140]))
        if at1.vazou_raciocinio(limpo, pt=False) or _INTERNO.search(limpo):
            out.append(("texto interno para o cliente", t[:140]))
        if any(re.search(r"\b(?:baix|instal)\w*[^.\n]{0,30}\b" + re.escape(x) + r"\b", limpo, re.I) for x in velhos):
            out.append(("mandou baixar o app antigo", t[:120]))
        for u in re.findall(r"https?://([^\s/]+)", limpo):
            u = u.rstrip(".,;:)!*")
            if lk and u.lower() not in (lk, str(of.get("link_estorno") or "").split("//")[-1].split("/")[0].lower()) and re.search(r"pag", limpo, re.I) and not re.search(
                    r"play\.google|apple|youtu", u, re.I):
                out.append(("link de pagamento que não é o oficial", u))
        if re.search(r"(recebi|recebemos|chegou|caiu|confirmad)[^.!?\n]{0,25}(comprovante|pagamento|pix)|(comprovante|pagamento|pix)[^.!?\n]{0,20}(recebid|confirmad|caiu|chegou)", limpo, re.I) \
                and not f.get("pagou") and not re.search(r"\b(n[aã]o|ainda|quando|assim que|se|depois)\b", limpo, re.I):
            out.append(("disse que recebeu um pagamento que não existe", t[:140]))
        for fr in re.split(r"(?<=[.!?\n])\s+", limpo):
            if not re.search(r"(acesso|login|assinatura)[^.!?\n]{0,40}(venceu|vencid|expir)", fr, re.I) or re.search(r"\b(se|caso|quando|antes)\b|n[aã]o (?:est[aá] )?venc", fr, re.I):
                continue
            citado = next((lg for lg in meus if lg in fr), "")
            lg_u = citado or (nv if nv and any(r["login"].lower() == nv.lower() for r in renov) else at_)
            exp = (contas if t_ren and t_ren < m["t"] else antes).get(lg_u) or 0
            if lg_u and exp > agora + 86400:
                out.append(("disse que venceu e está em dia", t[:140]))
        import aparelho
        if aparelho.promete(limpo):
            out.append(("DISSE QUE TEM PARA IPHONE (é só Android)", t[:140]))
        if saida.NEGOU.search(limpo):
            out.append(("negou estorno/cancelamento", t[:120]))
        if nomes.cita(t):
            out.append(("citou nome que a equipe não usa mais", t[:140]))
        if revisor.preco_errado(limpo):
            out.append(("preço ou prazo fora da tabela", f"{revisor.preco_errado(limpo)} em “{t[:110]}”"))
        if not f.get("adulto") and re.search(r"\bcpf\b|\bsenha\b[^.?\n]{0,30}(por favor|\?)|mais de 18|titular da conta", limpo, re.I):
            out.append(("pediu dado que não precisa (CPF, senha, idade)", t[:140]))
        if not estilo:
            continue
        alvo = nv if nv in ja_logou else at_
        if alvo in ja_logou and contas.get(alvo) and pede(PEDE_LOGIN, limpo) and not pede(PEDE_ANTIGO, limpo) and not CONFIRMA_LOGIN.search(limpo) and not re.search(
                r"\b(novo|outro|se o seu aplicativo n[aã]o)\b", limpo, re.I) and not (nv and at_ and nv not in ja_logou):
            app = str(of.get("app") or "?")
            dele = " ".join(x["texto"] + str(x.get("anexo") or "").replace("print_", app + " ") for x in tr[:k] if x["quem"] == "cliente")
            do_oficial = app.lower() in limpo.lower() and re.search(r"\b(?:baix\w+|instal\w+|que aparece n)", limpo, re.I) and str(ctx.get("app_cli") or "?").lower() != app.lower()
            if not do_oficial and (not re.search(r"\bbaixe\b", limpo, re.I) or re.search(re.escape(app), dele, re.I)):
                out.append(("pediu o login que já tinha", t[:140]))
        n = re.sub(r"\W+", " ", limpo.lower()).strip()
        if len(n) > 50 and n in txts:
            out.append(("mensagem repetida igual", t[:100]))
        txts.append(n)
    return out
