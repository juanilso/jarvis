"""Mensagens automáticas, liga/desliga de recursos e proteção do número (editáveis no 📱)."""
import json
import os
import random
import re
import hashlib
import threading
import time

import jarvis_core as core

ARQ = os.path.join(core.CONFIG_DIR, "atendimento", "config.json")
ARQ_VAR = os.path.join(core.CONFIG_DIR, "atendimento", "variacoes.json")
_gerando = set()
_lock = threading.Lock()

# Variáveis: {nome} {login} {valor} {vencimento} {falta}. Várias versões separadas por || (o robô sorteia uma).
MENSAGENS = {
    "pag_confirmado": ("✅ Pagamento de {valor} recebido! Seu acesso *{login}* já está ativo até *{vencimento}*. Obrigado! 🙌"
                       " || Recebemos seu pagamento de {valor}, {nome}! ✅ O acesso *{login}* está ativo até *{vencimento}*. 🙌"),
    "pag_renovado": "✅ Pagamento de {valor} recebido e acesso *{login}* renovado até *{vencimento}*! Obrigado! 🙌",
    "pag_liberando": "✅ Pagamento recebido! Estou liberando seu acesso e confirmo por aqui em instantes. 🙏",
    "pag_plano_conferir": ("Recebi o seu pagamento de {valor} ✅. Esse valor é de um plano diferente dos que tenho aqui, então "
                           "o responsável vai confirmar os meses e as telas do seu login *{login}* e eu te aviso assim que "
                           "estiver liberado. 🙏"),
    "pag_pedir_login": ("Olá {nome}! ✅ Recebemos seu pagamento de {valor}. Para eu liberar seu acesso, me envia o seu "
                        "*login (usuário)* do aplicativo, por favor."
                        " || Oi {nome}, tudo bem? Seu pagamento de {valor} chegou! ✅ Me passa o seu *usuário* do app "
                        "para eu liberar?"),
    "pag_nao_ativou": ("Olá {nome}! ✅ Recebemos o seu pagamento de {valor}. Só não consegui fazer a ativação automática porque o "
                       "seu *login* não chegou junto com o pagamento. Me manda o *login (usuário)* que aparece no aplicativo (pode ser "
                       "um print da tela) que eu ativo na hora. Não precisa da senha. 🙏"
                       " || Oi {nome}, tudo bem? Seu pagamento de {valor} chegou! ✅ A ativação automática não aconteceu porque o "
                       "pagamento veio sem o *login*. Me passa o *usuário* que aparece no app (ou um print), sem a senha, que eu já ativo."),
    "pag_nao_ativou_errado": ("Olá {nome}! ✅ Recebemos o seu pagamento de {valor}. Só não consegui fazer a ativação automática porque "
                              "não encontrei o login *{login}*, que veio no pagamento. Se foi só um número trocado, me manda o *login* certo. "
                              "Se não, baixe o {app}{aparelhos}.{visual} Abra e me manda o *login* que aparece nele (pode ser um print da tela), "
                              "que eu ativo na hora com esse mesmo pagamento. 🙏"),
    "pag_lembrete_login": ("Oi {nome}! O seu pagamento de {valor} está guardado aqui ✅ e só falta o seu *login (usuário)* para eu "
                           "ativar. Me manda ele por aqui, ou um print da tela do aplicativo (sem a senha). Se não achar, me avisa "
                           "que eu te ajudo. 🙏"
                           " || Oi {nome}, passando para lembrar: recebemos o seu pagamento de {valor} ✅ e estou só esperando o seu "
                           "*login (usuário)* para liberar. Pode ser um print da tela do app. Não sabe onde ver? Me chama que eu "
                           "te mostro. 🙏"),
    "pag_aviso_renovado": ("Olá {nome}! ✅ Recebemos o seu pagamento de {valor} e o seu acesso *{login}* já está renovado até "
                           "*{vencimento}*. Pode abrir o aplicativo e usar normalmente. Qualquer coisa, me chama por aqui. 🙌"
                           " || Oi {nome}! Deu tudo certo com o seu pagamento de {valor} ✅ O acesso *{login}* foi renovado e vale até "
                           "*{vencimento}*. É só abrir o aplicativo. Qualquer coisa, me chama aqui mesmo. 🙌"),
    "pag_app_renovado": ("Olá {nome}! ✅ Recebemos o seu pagamento de {valor} e o seu app já está renovado. Pode abrir e usar "
                         "normalmente. Qualquer coisa, me chama por aqui. 🙌"
                         " || Oi {nome}! Seu pagamento de {valor} chegou ✅ e o seu app já está renovado. É só abrir e usar. "
                         "Qualquer coisa, me chama aqui mesmo. 🙌"),
    "pag_login_nao_achado": ("Não encontrei esse login. 🤔 Se foi só um número trocado, me manda o certo. Se não, o caminho mais rápido é este: baixe o "
                             "{app}{aparelhos}.{visual} Abra e me manda o *login* que aparece nele (pode ser um print da tela), que eu ativo na hora com "
                             "o pagamento que já está aqui."),
    "login_nao_encontrado_enquanto": ("📲 Enquanto isso: não encontrei o login *{login}* aqui. Se foi só um número trocado, me manda o certo. Se não, já adianta e baixa o "
                                      "{app}{aparelhos}.{visual} Abra e me manda o *login* que aparece nele: é nele que o seu acesso vai ficar."),
    "login_nao_encontrado_de_novo": ("Esse também não apareceu aqui. 🙏 Então vamos resolver de vez: baixe o {app} na Play Store.{visual} Abra e me manda uma foto da "
                                     "tela com o *login* que aparece nele. É com ele que eu ativo o seu acesso."),
    "login_nao_encontrado_oficial": ("Não encontrei esse login. 🤔 Abra o {app} e me manda uma *foto da tela* com o login aparecendo, que eu confiro na hora."),
    "so_android": ("O aplicativo funciona só em aparelhos *Android*: celular ou tablet Android, TV com Android (Google TV) ou TV Box. No iPhone e no iPad ele não "
                   "instala. 😕 Você tem algum aparelho Android para assistir? Se tiver, baixe o {app} na Play Store, abra e me manda o *login* que aparece nele."),
    "so_android_de_novo": ("No iPhone e no iPad não tem jeito mesmo 😕 Só em Android. Se alguém da casa tiver um celular Android, dá para usar nele; na TV, funciona se ela for "
                           "Android ou com um *TV Box* ligado nela. Algum desses serve para você?"),
    "pag_login_desisto": "Não consegui achar esse login. 😕 Já avisei o atendente, ele te chama em instantes!",
    "pag_aguardando": ("Achei o seu login *{login}* aqui. 👍 O pagamento ainda não apareceu no sistema; assim que ele "
                       "cair eu renovo na hora e te aviso aqui. Se puder, me manda o comprovante."),
    "pag_pedir_comprovante": ("Achei o seu login *{login}* aqui. 👍 O pagamento ainda não apareceu no sistema: se você "
                              "já pagou, me manda o *comprovante* (print ou PDF do PIX) que eu libero na hora. Se ainda "
                              "não pagou, me avisa que eu te passo como fazer."),
    "saida_estorno_registrado": ("Tudo bem, respeito a sua decisão e sinto muito pelo transtorno 🙏 Registrei agora o seu pedido de "
                                 "estorno com o responsável, que é quem faz a devolução. Você não precisa mandar mais nada: assim "
                                 "que ele responder, eu volto a falar com você por aqui.{link}"),
    "pag_pedir_dados_pix": ("O comprovante ainda não chegou aqui para mim. Se não conseguir mandar, sem problema: me diz o *nome completo* de quem fez o PIX, o "
                            "*valor* e a *hora*, que eu localizo o pagamento e ativo o login *{login}*.||"
                            "Dá para resolver sem o comprovante 👍 Me diz o *nome completo* de quem fez o PIX, o *valor* e o *horário*: com isso eu acho o "
                            "pagamento e ativo o login *{login}*."),
    "saida_ja_cancelado": ("Fica tranquilo: a sua assinatura já está *cancelada* desde {quando} ✅ Nada mais vai ser cobrado.||"
                           "Está *cancelada* sim, desde {quando} ✅ Você não precisa fazer mais nada."),
    "saida_cancelado": ("Pronto, a sua assinatura está *cancelada* ✅ A renovação só acontece se você fizer um novo pagamento, então nada mais vai ser "
                        "cobrado.{ate} Obrigado pelo tempo que ficou com a gente! Se quiser voltar, é só me chamar por aqui 🙏"),
    "pag_comprovante_antigo": ("Esse comprovante é de *{data}*, de um pagamento antigo, e não vale para renovar agora 😕 Para "
                               "renovar, é só pagar{link} e me mandar o *comprovante novo*{falta}, que eu ativo na hora."),
    "pag_comprovante_antigo_de_novo": ("Conferi aqui, e este comprovante também é de *{data}* 😕 Preciso do comprovante do PIX "
                                       "de agora: no app do banco, abra o *Extrato*, toque no pagamento de hoje e em "
                                       "*Compartilhar*. Se ainda não pagou, dá para pagar{link}."),
    "pag_login_anotado": ("Anotei o seu login *{login}* ✅ Quando fizer o pagamento{link}, me manda o *comprovante* por aqui "
                          "que eu ativo na hora."),
    "pag_troca_confirmar_antigo": ("Achei o seu login novo *{login}* ✅ O login do aplicativo antigo é o *{antigo}*? Se for esse, me "
                                   "responde *sim* que eu passo os dias que faltam para o novo, sem cobrar nada."),
    "pag_troca_pedir_antigo": ("Achei o seu login novo *{login}* ✅ Agora me manda o *login do aplicativo antigo* (ou um print "
                               "da tela dele): os dias que ainda faltam lá eu passo para este, sem cobrar nada."),
    "pag_comprovante_pedir_login": ("Recebi o seu comprovante. ✅ Agora me manda o seu *login (usuário)* que aparece no "
                                    "aplicativo {app} (pode ser um print da tela) que eu já renovo."),
    "pag_comprovante_app_novo": ("Recebi o seu pagamento ✅ Agora instale o aplicativo {app}{aparelhos}, abra e me "
                                 "mande o *login* que aparece nele (pode ser um print da tela). Assim que você mandar, "
                                 "eu ativo com esse pagamento — não precisa mandar o comprovante de novo. 😉"),
    "pag_comprovante_conferir": ("Recebi o seu comprovante. 🙏 Preciso só conferir um detalhe dele e já te confirmo por "
                                 "aqui, em instantes."),
    "pag_unitv": ("Entendi! 👍 Então faz assim: baixe o aplicativo {app}{aparelhos}, abra e me mande aqui o *login* "
                  "que aparece nele. Assim que você mandar, eu já ativo. ✅"),
    "pag_acesso_novo": ("Pronto {nome}! ✅ Criei um acesso novo para você e já ativei com o seu pagamento{ate}. "
                        "Os dados estão logo abaixo: é só colocar esse *usuário* e *senha* no aplicativo. "
                        "Se o seu aplicativo não tiver onde digitar usuário e senha, baixe o {app} e me mande o "
                        "login que aparecer nele, que eu passo a sua assinatura para ele."),
    "pag_tv_aguardar": ("Entendi, no aplicativo da TV o login não aparece. 👍 Já avisei o atendente: ele vai te "
                        "chamar aqui para concluir a renovação, só aguarda um pouquinho."),
    "pag_ja_renovado": ("Seu pagamento de {valor} já foi confirmado e o acesso *{login}* já está renovado até "
                        "*{vencimento}*{telas}. ✅ É só usar normalmente!"
                        " || Tudo certo, {nome}! O acesso *{login}* já foi renovado: vale até *{vencimento}*{telas}. 🙌"),
    "login_nao_encontrado": ("Não encontrei esse login. 🤔 Se foi só um número trocado, me manda o certo. Se não, baixe o {app}{aparelhos}.{visual} Abra e me manda o "
                             "*login* que aparece nele (pode ser um print da tela): é com ele que eu ativo o seu acesso."),
    "consulta_ativo": "Seu acesso *{login}* está ativo até *{vencimento}* ({falta}). ✅",
    "consulta_vencido": ("Seu acesso *{login}* venceu em *{vencimento}*. 😕 Para renovar, é só fazer o pagamento "
                         "que a liberação é automática."),
    "teste_ja_fez": "Você já fez um teste nos últimos 30 dias. 🙂 Se quiser, te passo como assinar!",
    "app_errado": ("O aplicativo da sua foto está *em manutenção* e não dá mais para ativar nem renovar nele. 😕 O certo agora é o {app}{aparelhos}.{visual} "
                   "Baixe na loja, abra e me manda o *login* que aparece nele (pode ser um print da tela). Se você ainda tem dias no antigo, eu passo para ele sem cobrar nada. 👍"),
    "app_errado_pago": ("O seu pagamento já está aqui ✅ Só não ativei porque o aplicativo da sua foto está *em manutenção* e não funciona mais. Baixe o {app}{aparelhos}.{visual} "
                        "Abra e me manda o *login* que aparece nele (pode ser um print): eu ativo na hora, com esse mesmo pagamento."),
    "app_errado_dias": ("O seu pagamento de {valor} está confirmado ✅ Só que o aplicativo da sua foto está *em manutenção* e não funciona mais. Baixe o {app}{aparelhos}.{visual} "
                        "Abra e me manda o *login* que aparece nele (pode ser um print): eu passo os seus dias para lá, sem cobrar nada."),
    "app_errado_enquanto": ("📲 Enquanto isso, já adianta uma coisa: o aplicativo da sua foto está *em manutenção* e não funciona mais. Baixe o {app}{aparelhos}.{visual} Abra e me "
                            "manda o *login* que aparece nele: é nele que o seu acesso vai ficar."),
    "app_errado_login": ("O login *{login}* é do aplicativo que está *em manutenção*, por isso não consigo ativar nele. 🙏 Quem funciona agora é o {app}{aparelhos}. Em qual "
                         "aparelho você assiste (TV, TV Box, celular)? Me diz que eu te ajudo a instalar; depois é só me mandar o *login* que aparecer nele."),
    "app_parado": ("O seu acesso está ativo ✅ Quem parou foi o aplicativo: esse que você usa está *em manutenção* e não funciona mais, por isso não abre. Baixe o "
                   "{app}{aparelhos}.{visual} Abra e me manda o *login* que aparece nele (pode ser um print): eu passo os seus dias para lá, sem cobrar nada."),
    "socorro_pedir_login": "Vou resolver isso com você agora 👍 Me manda o *login* que aparece no aplicativo, ou uma foto da tela, que eu confiro aqui na hora.",
    "socorro_reabrir": ("Acabei de ativar o seu acesso *{login}*, e o aplicativo que já estava aberto ainda não sabe disso. 😉 Feche ele por completo, espere 1 minuto e abra de "
                        "novo. Se continuar sem abrir, me avisa aqui que eu crio um login novo para você na hora."),
    "socorro_novo": ("Vou resolver agora 👍 Criei um *login novo* para você, já ativado com o mesmo tempo do outro (até *{vencimento}*). {no_app}, abra a parte da *conta* ou "
                     "*configurações*, toque em *sair* e entre com os dados abaixo. Abriu? Me conta! Se não tiver onde digitar, ou se continuar sem abrir, {depois}."),
    "socorro_oficial": ("Entendi, então vamos resolver de vez 👍 Baixe o {app}{aparelhos}.{visual} Abra e me manda o *login* que aparece nele (pode ser um print da tela): eu passo "
                        "{quanto} para lá, sem cobrar nada.{ja_usa}"),
    "socorro_oficial_agora": ("O seu acesso *{login}* já está ativo ✅ Feche o aplicativo por completo e abra de novo. Continuou sem abrir? Não precisa insistir nele: baixe o "
                              "{app}{aparelhos}.{visual} Abra e me manda o *login* que aparece nele (pode ser um print da tela): eu passo {quanto} para lá, sem cobrar nada.{ja_usa}"),
    "socorro_vencido": ("O seu acesso *{login}* venceu em *{vencimento}*. Para voltar, é só pagar{link} e me mandar o *comprovante*. E como o seu aplicativo não está abrindo, já "
                        "aproveita e baixa o {app}{aparelhos}.{visual} Abra e me manda o *login* que aparece nele: eu ativo direto nele."),
    "socorro_insiste": ("Entendo, você já estava acostumado com ele 🙏 Mas, se esse aplicativo não abre aí, renovar ou mexer nele não vai resolver. O que está funcionando é o "
                        "{app}, e você não perde nada: os seus dias passam para lá. Baixe na Play Store, abra e me manda o *login* que aparece nele. Em qual aparelho você "
                        "assiste? Se precisar, eu te ajudo a instalar."),
    "socorro_insiste_de_novo": ("Vamos resolver de vez 👍 São só 2 passos:\n1) na *Play Store*, procure {app} e instale.{visual}\n2) abra e me manda uma foto da tela com o "
                                "*login*.\nO resto é comigo, sem cobrar nada."),
    "socorro_anotei": ("Anotei o *{login}* ✅ Os dias dele estão guardados aqui. Agora falta só o *login* que aparece no {app}: baixe na Play Store, abra e me manda (pode ser uma foto "
                       "da tela), que eu passo tudo para lá."),
    "socorro_ok": "Que bom que deu certo! 🙌 Pode usar só o login novo (*{login}*), o antigo não precisa mais. Qualquer coisa, é só me chamar.",
    "app_errado_de_novo": ("Essa tela ainda é do aplicativo que está *em manutenção*. 🙏 Procure na loja por {app}.{visual} Instalou? Abra e me manda um print da tela dele, com o "
                           "*login* aparecendo. Se já é ele, me manda um print da tela inicial, com o nome do aplicativo."),
    "adulto_idade": "Libero sim! 👍 Só me confirma: você é o titular da conta e tem *18 anos ou mais*?",
    "adulto_pedir_login": "Me passa o seu *login (usuário)* do aplicativo que eu já faço isso para você. 🙂",
    "adulto_ok": "Pronto! ✅ O conteúdo adulto (canais e filmes) já está liberado no seu acesso *{login}*. Se não aparecer, feche e abra o aplicativo de novo.",
    "adulto_ja": "O conteúdo adulto já está liberado no seu acesso *{login}*. 👍 Se não estiver aparecendo, feche e abra o aplicativo de novo.",
    "adulto_tirado": "Pronto! ✅ O conteúdo adulto não faz mais parte do seu acesso *{login}*. Feche e abra o aplicativo para atualizar a lista.",
    "adulto_login_errado": "Não encontrei o login *{login}* aqui. Me manda o login certinho, do jeito que aparece no aplicativo (pode ser um print da tela).",
    "adulto_menor": "Esse conteúdo só pode ser liberado para o titular da conta com *18 anos ou mais*. Posso te ajudar em mais alguma coisa? 🙂",
    "adulto_menor_de_novo": "Entendo, mas esse conteúdo eu não consigo liberar por aqui. 🙏 Todo o resto do aplicativo continua funcionando normalmente para você.",
    "adulto_erro": "Vou verificar isso aqui para você e já te retorno. 🙏",
    "nome_saiu": ("Ele não faz mais o atendimento por aqui. Agora quem cuida de tudo é a nossa equipe, e eu resolvo com você 😊 Me diz do que você precisa?"
                  " || Quem atende agora é a nossa equipe; ele não está mais no atendimento. Pode falar comigo que eu resolvo por aqui 😊 Do que você precisa?"),
}
NOMES_MENSAGENS = {
    "pag_confirmado": "Pagamento recebido (acesso já estava renovado)",
    "pag_renovado": "Pagamento recebido e renovado pelo Jarvis",
    "pag_liberando": "Pagamento recebido, renovação manual (você renova)",
    "pag_plano_conferir": "Pagamento com valor fora da tabela de planos: o dono confirma meses/telas",
    "pag_pedir_login": "Pagamento recebido sem login: pedir o login",
    "pag_nao_ativou": "Aviso “não renovado”: recebemos, mas faltou o login para ativar",
    "pag_nao_ativou_errado": "Aviso “não renovado”: recebemos, mas o login informado não existe",
    "pag_lembrete_login": "Lembrete único: pagou, pedimos o login e não respondeu em 2 h",
    "pag_aviso_renovado": "Todo pagamento renovado: avisar o cliente que não chamou",
    "pag_app_renovado": "Aviso “renovado” sem dar para mostrar login e validade",
    "pag_ja_renovado": "Cliente avisa que pagou e o Jarvis já tinha renovado",
    "pag_login_nao_achado": "Login do pagamento não existe: ensinar a achar no app (Perfil)",
    "pag_login_desisto": "Login inválido 3 vezes: chamar o atendente",
    "pag_aguardando": "Cliente mandou o login, mas o pagamento ainda não apareceu",
    "pag_pedir_comprovante": "Cliente mandou o login, pagamento não apareceu: pedir o comprovante",
    "saida_estorno_registrado": "Insistiu no estorno: pedido registrado com você",
    "pag_pedir_dados_pix": "Diz que pagou, não manda o comprovante: pede quem pagou, valor e hora",
    "saida_ja_cancelado": "Fala em cancelar de novo e já está cancelado",
    "saida_cancelado": "Cancelamento confirmado pelo cliente",
    "pag_comprovante_antigo": "Comprovante de outro mês/ano: dizer a data e pedir um pagamento novo",
    "pag_comprovante_antigo_de_novo": "Mandou de novo um comprovante antigo",
    "pag_login_anotado": "Cliente só mandou o login (ainda não disse que pagou): anotar e esperar",
    "pag_troca_confirmar_antigo": "Troca de app sem pagamento: confirmar o login antigo que já temos",
    "pag_troca_pedir_antigo": "Troca de app sem pagamento: pedir o login antigo para passar os dias",
    "pag_comprovante_pedir_login": "Comprovante válido, falta o login: pedir o login",
    "pag_comprovante_conferir": "Comprovante não passou nas regras: dizer que vai conferir",
    "pag_comprovante_app_novo": "Pagamento ok, cliente trocando de app: pedir o login do app novo",
    "pag_unitv": "App do cliente não tem login/senha: baixar o app oficial e mandar o login de lá",
    "pag_acesso_novo": "Cliente não sabe o login: acesso novo criado e já ativado (usuário e senha)",
    "pag_tv_aguardar": "Cliente usa o app da TV (sem login visível): pedir para aguardar você",
    "login_nao_encontrado": "Login informado não existe: conferir ou baixar o app oficial",
    "login_nao_encontrado_enquanto": "Comprovante em conferência e o login não existe: conferir ou já baixar o oficial",
    "login_nao_encontrado_de_novo": "Outro login que não existe: baixar o app oficial",
    "login_nao_encontrado_oficial": "Login que não existe, e ele já usa o app oficial: pedir foto da tela",
    "so_android": "📱 Perguntou de iPhone/iPad: o app é só para Android",
    "so_android_de_novo": "📱 Insistiu no iPhone/iPad",
    "consulta_ativo": "Consulta: acesso ativo",
    "consulta_vencido": "Consulta: acesso vencido",
    "teste_ja_fez": "Teste: cliente já fez um",
    "app_errado": "📲 Print de outro app (em manutenção): baixar o oficial",
    "app_errado_pago": "📲 Já pagou, mas o print é de outro app: baixar o oficial para ativar",
    "app_errado_dias": "📲 Pagamento já renovou o login do app errado: baixar o oficial e passar os dias",
    "app_errado_enquanto": "📲 Comprovante em conferência e o print é de outro app: já ir baixando o oficial",
    "app_errado_login": "📲 O login que ele mandou é do app em manutenção: ajudar a instalar o oficial",
    "app_parado": "📲 Já renovado, mas o app dele é outro e não abre: baixar o oficial e passar os dias",
    "socorro_pedir_login": "🛟 O app não abre e não sabemos o login: pedir",
    "socorro_reabrir": "🛟 Acabou de renovar e não abriu: fechar e abrir antes de criar login novo",
    "socorro_novo": "🛟 App ativado que não abre: login novo com o mesmo tempo (usuário e senha vão logo abaixo)",
    "socorro_oficial": "🛟 O app não funciona para ele: trocar para o app oficial, passando os dias",
    "socorro_oficial_agora": "🛟 Acabou de renovar e o app não abre: reabrir ou trocar para o app oficial",
    "socorro_vencido": "🛟 O app não abre e o acesso venceu: pagar e já baixar o app oficial",
    "socorro_insiste": "🛟 Insiste no app que não funciona para ele: explicar e mandar para o oficial",
    "socorro_insiste_de_novo": "🛟 Continua insistindo: os 2 passos do app oficial",
    "socorro_anotei": "🛟 Mandou o login do app que não funciona: anotar e pedir o do app oficial",
    "socorro_ok": "🛟 O login novo funcionou",
    "app_errado_de_novo": "📲 Mandou de novo o print do app errado",
    "adulto_idade": "🔞 Conteúdo adulto: confirmar titular e 18 anos",
    "adulto_pedir_login": "🔞 Conteúdo adulto: pedir o login",
    "adulto_ok": "🔞 Conteúdo adulto liberado",
    "adulto_ja": "🔞 Conteúdo adulto: já estava liberado",
    "adulto_tirado": "🔞 Conteúdo adulto retirado",
    "adulto_login_errado": "🔞 Conteúdo adulto: login não encontrado",
    "adulto_menor": "🔞 Conteúdo adulto: não confirmou 18 anos",
    "adulto_menor_de_novo": "🔞 Conteúdo adulto: insistiu sem ser maior de 18",
    "adulto_erro": "🔞 Conteúdo adulto: a API falhou (vou verificar)",
    "nome_saiu": "Cliente pergunta por quem não atende mais (🚫 nomes que a equipe não cita)",
}
RECURSOS = {"pagamentos": True, "teste": True, "consulta": True, "jogos": True,
            "calar_quando_respondo": True,
            "variar": True,
            "login_novo": False,  # 🛟 app que não abre: antes de mandar para o app oficial, cria outro login no mesmo app (o dono, 29/12: direto para o oficial)
            "revisor": True,  # uma IA rápida relê a resposta com os fatos e aponta erro (as regras exatas do revisor valem sempre)
            "ler_midia": True,  # ouve áudios (transcreve) e entende imagens/vídeos do cliente
            "ia_caprichada": False}  # usa o modelo mais forte (entende melhor, custa mais) no atendimento  # o Jarvis cria versões diferentes de cada mensagem automática (evita texto repetido)  # False: o robô segue respondendo mesmo quando você responde (cale com #eu)
VOZ = {"modo": "quando_audio",          # nunca | quando_audio (cliente mandou áudio ou pediu) | sempre
       "texto_junto": "quando_precisa"}  # sempre | quando_precisa (link, Pix, código) | nunca
DONO = {"numero": "",      # seu WhatsApp pessoal (ou o próprio número do atendimento: ela fala na conversa "você")
        "meus_numeros": "",  # OUTROS números seus (separados por vírgula): também são reconhecidos como você
        "avisos": True,     # a Juliana te avisa por lá quando um cliente precisa de você, o WhatsApp cai etc.
        "conversar": True,  # o que você escreve/fala nessa conversa vai para o agente (e ele responde por lá)
        "agente": "juliana",  # quem responde a VOCÊ neste número: "juliana" (atendimento) ou "reginaldo" (pessoal)
        "outros": [],        # outras pessoas que falam com o Reginaldo: [{"numero": "55…", "nome": "Maria (esposa)"}]
        "grupo": "", "grupo_nome": "",  # grupo do WhatsApp onde o Reginaldo responde (vocês + este número)
        "grupo_so_nome": False}  # no grupo, só responde quando alguém chamar "Reginaldo"
VOZ_OPCOES = {"modo": ("nunca", "quando_audio", "sempre"), "texto_junto": ("sempre", "quando_precisa", "nunca")}
PROTECAO = {
    "digitando": True,           # marca como visto e mostra "digitando…" antes de responder
    "atraso_min": 2, "atraso_max": 6,   # segundos de pausa antes de responder (+ tempo de "digitar")
    "agrupar_seg": 7,            # espera o cliente terminar: mensagens seguidas viram UMA resposta
    "max_por_minuto": 12,        # respostas do robô por minuto (todas as conversas)
    "intervalo_proativas": 45,   # segundos entre mensagens que o robô inicia (pagamentos)
    "max_proativas_hora": 30,
    "silencio_inicio": "22:00", "silencio_fim": "08:00",  # mensagens que o robô inicia ficam na fila nesse horário
}


def carregar():
    try:
        salvo = json.load(open(ARQ, encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        salvo = {}
    return {"mensagens": {**MENSAGENS, **{k: v for k, v in (salvo.get("mensagens") or {}).items() if k in MENSAGENS and v}},
            "recursos": {**RECURSOS, **{k: bool(v) for k, v in (salvo.get("recursos") or {}).items() if k in RECURSOS}},
            "protecao": {**PROTECAO, **{k: v for k, v in (salvo.get("protecao") or {}).items() if k in PROTECAO}},
            "voz": {**VOZ, **{k: v for k, v in (salvo.get("voz") or {}).items() if v in VOZ_OPCOES.get(k, ())}},
            "modo": salvo.get("modo") if salvo.get("modo") in ("atendimento", "pessoal") else "atendimento",
            "dono": {**DONO, **{k: v for k, v in (salvo.get("dono") or {}).items() if k in DONO}}}


def salvar(novo):
    atual = carregar()
    for k, v in (novo.get("mensagens") or {}).items():
        if k in MENSAGENS:
            atual["mensagens"][k] = str(v)[:1500].strip() or MENSAGENS[k]
    for k, v in (novo.get("recursos") or {}).items():
        if k in RECURSOS:
            atual["recursos"][k] = bool(v)
    for k, v in (novo.get("voz") or {}).items():
        if v in VOZ_OPCOES.get(k, ()):
            atual["voz"][k] = v
    if novo.get("modo") in ("atendimento", "pessoal"):
        atual["modo"] = novo["modo"]
    for k, v in (novo.get("dono") or {}).items():
        if k == "numero":
            n = re.sub(r"\D", "", str(v or ""))[:15]
            atual["dono"]["numero"] = "55" + n if len(n) in (10, 11) else n  # sem o código do país: Brasil
        elif k == "agente":
            if v in ("juliana", "reginaldo"):
                atual["dono"]["agente"] = v
        elif k == "outros":
            lista = []
            for x in (v or [])[:10]:
                n = re.sub(r"\D", "", str((x or {}).get("numero") or ""))[:15]
                if len(n) >= 10:
                    lista.append({"numero": "55" + n if len(n) in (10, 11) else n, "nome": str(x.get("nome") or "")[:40].strip()})
            atual["dono"]["outros"] = lista
        elif k == "grupo":
            atual["dono"]["grupo"] = str(v or "") if re.fullmatch(r"[\w.\-]{5,60}@g\.us", str(v or "")) or not v else atual["dono"]["grupo"]
        elif k == "meus_numeros":  # outros números seus (vírgula)
            atual["dono"]["meus_numeros"] = ", ".join(x for x in (re.sub(r"\D", "", y) for y in re.split(r"[,;/\n]+", str(v or "")))
                                                      if 10 <= len(x) <= 15)[:300]
        elif k == "grupo_nome":
            atual["dono"]["grupo_nome"] = str(v or "")[:60]
        elif k in DONO:
            atual["dono"][k] = bool(v)
    for k, v in (novo.get("protecao") or {}).items():
        if k not in PROTECAO:
            continue
        if isinstance(PROTECAO[k], bool):
            atual["protecao"][k] = bool(v)
        elif isinstance(PROTECAO[k], int):
            try:
                atual["protecao"][k] = max(0, min(int(float(v)), 3600))
            except (TypeError, ValueError):
                pass
        elif re.fullmatch(r"\d{1,2}:\d{2}", str(v)) or str(v) == "":
            atual["protecao"][k] = str(v)
    os.makedirs(os.path.dirname(ARQ), exist_ok=True)
    with _lock:
        tmp = ARQ + ".tmp"
        json.dump(atual, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        os.replace(tmp, ARQ)
    return atual


def voz():
    return carregar()["voz"]


def dono():
    return carregar()["dono"]


def recurso(nome):
    return carregar()["recursos"].get(nome, True)


def protecao():
    return carregar()["protecao"]


class _Seguro(dict):
    def __missing__(self, k):
        return ""


def _ler_var():
    try:
        return json.load(open(ARQ_VAR, encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def variacoes(chave, modelos):
    """Versões criadas pelo Jarvis para a mensagem (geradas 1 vez, refeitas se você mudar o texto ou a cada 7 dias).
    Na primeira vez devolve [] e gera em segundo plano."""
    if not modelos or not recurso("variar"):
        return []
    h = hashlib.sha1("||".join(modelos).encode()).hexdigest()[:12]
    item = _ler_var().get(chave) or {}
    valido = item.get("h") == h
    if valido and time.time() - item.get("t", 0) < 7 * 86400:
        return item.get("lista", [])
    if (chave, h) not in _gerando:
        _gerando.add((chave, h))

        def gerar():
            try:
                import atendimento
                lista = []
                for base in modelos[:2]:
                    lista += [x for x in atendimento.gerar_variacoes(base, 6 if len(modelos) == 1 else 4) if x not in lista]
                with _lock:
                    d = _ler_var()
                    d[chave] = {"h": h, "t": time.time(), "lista": lista[:10]}
                    os.makedirs(os.path.dirname(ARQ_VAR), exist_ok=True)
                    json.dump(d, open(ARQ_VAR, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            except Exception as e:  # noqa: BLE001
                print("variações:", chave, type(e).__name__, e, flush=True)
            finally:
                _gerando.discard((chave, h))
        threading.Thread(target=gerar, daemon=True).start()
    return item.get("lista", []) if valido else []


def msg(chave, **v):
    """Escolhe uma das versões (as suas, separadas por ||, e as criadas pelo Jarvis) e preenche as variáveis."""
    modelos = [m.strip() for m in carregar()["mensagens"].get(chave, MENSAGENS.get(chave, "")).split("||") if m.strip()]
    try:
        import variar
        extras = [x for x in variacoes(chave, modelos) if x not in modelos and any(variar.mesmo_sentido(m, x) for m in modelos)
                  and ("{app}" in x or not all("{app}" in m for m in modelos))]  # (versão que esqueceu de dizer qual app baixar não serve)
    except Exception as x:  # noqa: BLE001
        print("variações: conferir sentido:", type(x).__name__, flush=True)
        extras = []
    todas = modelos + extras
    texto = random.choice(todas) if todas else ""
    texto = texto.format_map(_Seguro({k: ("" if x is None else x) for k, x in v.items()})) if "{" in texto else texto
    texto = re.sub(r"\s+([,!?.])", r"\1", texto)       # "Olá !" -> "Olá!" quando {nome} está vazio
    texto = re.sub(r",(?=[!?.])", "", texto)            # "R$ 30,00, !" -> "R$ 30,00!"
    return re.sub(r"[ \t]{2,}", " ", texto).strip()
