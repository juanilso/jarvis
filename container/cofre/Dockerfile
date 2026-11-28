# Cofre do Jarvis: o único contêiner que lê as senhas (Vaultwarden pelo Bitwarden CLI). Sem volume dos agentes.
# Também tem o navegador do cofre (Playwright/Chromium) para entrar nos portais sem entregar a senha ao agente.
FROM node:20-bookworm-slim
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/ms-playwright
RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-pip ca-certificates tzdata openssl libatomic1 \
 && rm -rf /var/lib/apt/lists/*
RUN npm install -g @bitwarden/cli && npm cache clean --force
# navegador do cofre (portais): o "driver" do Playwright precisa da libatomic1 (instalada acima)
RUN pip3 install --no-cache-dir --break-system-packages "playwright>=1.48,<2" \
 && apt-get update && python3 -m playwright install --with-deps chromium \
 && rm -rf /var/lib/apt/lists/*
ENV TZ=America/Sao_Paulo PYTHONUNBUFFERED=1
COPY broker.py portais.py /opt/cofre/
RUN useradd -m -u 1500 cofre && mkdir -p /segredos-cofre && chown cofre:cofre /segredos-cofre && chmod 700 /segredos-cofre
USER cofre
EXPOSE 8080
CMD ["python3", "/opt/cofre/broker.py"]
