#!/usr/bin/env bash
# Inicia o container e espera a porta local abrir.
# Chamado pelo ExecStartPre das unidades homelab-proxy-<servico>.service.
set -euo pipefail

container="${1:?nome do container obrigatorio}"
port="${2:?porta obrigatoria}"
timeout_secs="${3:-90}"
lock="/run/homelab-on-demand.lock"

if ! docker inspect "$container" >/dev/null 2>&1; then
  echo "homelab-wake: container nao encontrado: $container" >&2
  exit 1
fi

# Serializa com o coletor de ociosidade para o container nao ser parado
# enquanto esta sendo iniciado.
(
  flock 9
  docker start "$container" >/dev/null
) 9>"$lock"

deadline=$((SECONDS + timeout_secs))
while (( SECONDS < deadline )); do
  if (exec 3<>"/dev/tcp/127.0.0.1/${port}") 2>/dev/null; then
    exit 0
  fi
  sleep 1
done

echo "homelab-wake: timeout aguardando ${container} em 127.0.0.1:${port}" >&2
exit 1
