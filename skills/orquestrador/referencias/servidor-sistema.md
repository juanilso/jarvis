# Configurar o sistema do servidor (Ubuntu/Debian) — manual do Jarvis

Produção não aceita comando de alteração direto. Mudança de sistema (firewall, MySQL, serviços, pacotes) é PROPOSTA
que o dono aprova: `jarvis-servidor propor-comando <srv> --motivo "…" --script faz.sh --desfazer volta.sh
[--testes confere.sh] [--arquivos /etc/…,/etc/…] [--rede-min 5]`.

## Antes de propor (sempre)
1. Leia como está: `jarvis-servidor ssh <srv> "…"` só com leitura (ex.: `cat /etc/os-release`, `ufw status verbose`,
   `iptables -S`, `ss -ltnp`, `grep -R bind-address /etc/mysql`, `systemctl status mysql`).
2. Escreva os 3 scripts em arquivos: o que fazer, como DESFAZER exatamente (obrigatório) e os testes (saem com erro
   se algo ficou errado). Liste em --arquivos o que o script edita (o painel guarda antes e restaura no desfazer).
3. Explique ao dono em português simples o que muda e o risco. Ele aprova; você nunca aprova nem executa.

## Firewall / banco só para IPs conhecidos (exemplo do dono)
Objetivo: o MySQL (3306, ou a porta do banco) só aceita conexão de IPs da lista; o resto é recusado.
- Lista: o painel de hospedagem (o dono passa), os load balancers (`SELECT server_ip FROM streaming_servers`),
  o próprio servidor (127.0.0.1) e o IP público do Jarvis (a VPS do Jarvis: o dono informa ou veja em 🛠 Servidores
  de onde o Jarvis conecta). Se o cadastro do banco no Jarvis estiver SEM túnel SSH, o IP do Jarvis TEM que estar
  na lista — senão o Jarvis perde o banco (o desfazer automático volta em 5 min).
- Com `ufw` (Ubuntu): libere o SSH ANTES de qualquer outra coisa (`ufw allow <porta ssh>/tcp`), depois
  `ufw allow from <IP> to any port 3306 proto tcp` para cada IP e `ufw deny 3306/tcp`; só então `ufw --force enable`
  (se estava inativo). Desfazer: `ufw delete …` das regras criadas (ou `ufw --force reset` + regras anteriores
  guardadas com `ufw status numbered` antes) — ou deixe em --arquivos `/etc/ufw` e o desfazer só `ufw reload`.
- O Xtream usa portas próprias (painel, streams 25461/25463/80…): NUNCA feche essas — só a do banco.
- Também dá para restringir no MySQL (usuário@'IP' e `bind-address`), mas mexer em bind-address derruba conexões:
  prefira o firewall; se mexer, `--arquivos` com o .cnf e `systemctl restart mysql` no script e no desfazer.
- Testes sugeridos: `ufw status | grep 3306`, `ss -ltn | grep 3306`, `systemctl is-active mysql`.

## O que o painel faz na execução
Backup dos --arquivos em ~/.jarvis-backup/<id>/ no servidor; se mexe em rede, agenda DESFAZER AUTOMÁTICO
(--rede-min, padrão 5); roda o script (erro → desfaz na hora) e os testes (falhou → desfaz); abre uma conexão nova
(SSH e banco): entrou → cancela o desfazer automático; não entrou → o servidor volta sozinho. ⟲ Desfazer no 🗄.

## Nunca (o painel bloqueia)
Desligar/reiniciar, formatar, apagar o sistema, mexer em usuários/senhas/authorized_keys, parar o SSH, `curl … | sh`.
