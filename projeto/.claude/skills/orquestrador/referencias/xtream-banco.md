# Banco do Xtream UI — manual do Jarvis

Leia isto antes de consultar ou mexer na base de clientes do Xtream UI do dono. Confira sempre a realidade antes de
confiar no manual: `jarvis-xtream base esquema` mostra as tabelas que existem, as colunas de `users`, quantos
logins há de cada tipo e quais tabelas guardam dados de um login. Versões do Xtream mudam detalhes.

## As tabelas que importam
| Tabela | O que é |
|---|---|
| `users` | **Os logins dos clientes** (linhas). É a base que o dono quer limpar e consultar. |
| `reg_users` | **Administradores e revendedores do painel.** Nunca altere. |
| `user_output` | Formatos liberados para cada login (`user_id`). Sai junto quando o login é apagado. |
| `user_activity` | Histórico de quem assistiu o quê (`user_id`). Costuma ser enorme; sai junto. |
| `user_activity_now` | Quem está assistindo **agora**. Nunca se apaga login que aparece aqui. |
| `mag_devices`, `enigma2_devices` | Aparelhos MAG/Enigma ligados a um login (`user_id`), se existirem. |
| `bouquets` | Pacotes (listas de canais/filmes/séries). `users.bouquet` guarda os IDs liberados para o login (JSON). |
| `streams`, `streams_sys`, `stream_categories` | Canais/filmes/séries e o estado deles nos servidores. |
| `streaming_servers` | Servidores de transmissão (principal e balanceadores). |

## Colunas de `users` (as que valem para classificar)
- `id` (número do login no banco), `username` (o login que o cliente digita), `password` (nunca mostre).
- `is_trial` = 1 → **teste**. 0 → login pago.
- `enabled` = 0 → **desativado**. `admin_enabled` = 0 → **bloqueado** pelo administrador.
- `exp_date` → vencimento, em **UNIX timestamp** (segundos). Vazio/0 = sem vencimento.
- `created_at` → quando o login foi criado, também UNIX timestamp.
- `max_connections` (telas), `member_id` (revendedor que criou), `bouquet` (pacotes), `admin_notes`/`reseller_notes`.

## Definições (as mesmas do diagnóstico, testadas no servidor do dono)
| Tipo | Condição |
|---|---|
| teste | `is_trial = 1` |
| teste vencido | teste com `exp_date` já passado |
| vencido | `is_trial = 0` e `exp_date` preenchido e já passado |
| bloqueado | `admin_enabled = 0` |
| desativado | `enabled = 0` |
| ativo | `enabled = 1` e `admin_enabled = 1` e (sem vencimento ou vencimento no futuro) |

Datas: para consultar por período, converta para timestamp no horário de Brasília (as ferramentas já fazem):
`FROM_UNIXTIME(created_at)` mostra a data; `created_at >= UNIX_TIMESTAMP('2026-01-01')` compara (cuidado: usa o fuso do MySQL).

## O que o dono pede → o que você faz
- "Quantos testes eu tenho?" / "quantos testes de janeiro a março?" →
  `jarvis-xtream base contar teste --de 2026-01 --ate 2026-03` (`--por-mes` quebra mês a mês;
  `--campo vence` usa o vencimento em vez da criação). Tipos: teste, teste_vencido, vencido, bloqueado, desativado, ativo.
- "Faz o backup do banco" → `jarvis-xtream base backup` (banco inteiro, só leitura no servidor; fica no Jarvis, os 5
  últimos). Diga o nome do arquivo e o tamanho.
- "Limpa os testes de janeiro a março" / "apaga os vencidos de 2025" →
  `jarvis-xtream base limpar teste --de 2026-01 --ate 2026-03 --motivo "pedido do dono: limpeza de testes"`.
  Isso só PROPÕE: conta, mostra amostra e manda ao dono com código. Ele aprova (painel 🗄 ou `/aprovar_sql ID CÓDIGO`);
  aí o painel faz backup das linhas (de `users` e de todas as tabelas ligadas ao login) e da tabela `users` inteira,
  apaga numa transação e registra. Dá para desfazer. Login ativo e quem está assistindo agora nunca entram.
  Antes de propor, mostre ao dono a contagem (`contar`) para ele confirmar o período.
- Alteração pontual que não é limpeza (ex.: mudar telas de um login) → `jarvis-servidor propor` (ver SKILL).
- Rotina ("todo mês limpa os testes com mais de 60 dias"): crie uma rotina que roda `contar` e, se houver muitos,
  `limpar` — a proposta continua indo para o dono aprovar.

## Nunca
- Alterar `reg_users`, `streams`, servidores ou configurações do Xtream.
- Mostrar senhas de clientes.
- Rodar `mysql`/`ssh` direto: use `jarvis-xtream base …`, `jarvis-servidor sql` (consultas) e `jarvis-servidor propor`.
