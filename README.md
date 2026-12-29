# Homelab

Servidor pessoal de mídia e serviços auto-hospedados em um notebook com **Ubuntu Server**. O notebook roda **Docker Compose** para os serviços, **Tailscale** nativo para acesso remoto, **systemd** para ativar containers sob demanda, **UFW** como firewall e um **dashboard próprio somente para a LAN**. O provisionamento é feito por **Ansible** a partir de uma máquina controladora.

Opcionalmente, uma VPS **Oracle** com **Caddy** publica alguns serviços via HTTPS, usando a tailnet como caminho até o notebook. O notebook em si não expõe nenhuma porta diretamente à internet.

## Apresentação geral

```text
Clientes
 ├─ LAN (HTTP direto no IP do notebook)
 ├─ Tailnet (Tailscale)
 └─ HTTPS público (opcional)
        │
        ▼
   VPS Oracle (opcional)
    └─ Caddy (HTTPS, reverse proxy, página de espera)
        │ tailnet
        ▼
   Notebook Ubuntu Server ("homelab")
    ├─ Tailscale nativo (/var/lib/tailscale)
    ├─ UFW: entrada negada por padrão
    ├─ Dashboard local (IP da LAN:8090, sem tailnet/Caddy)
    ├─ systemd: sockets + systemd-socket-proxyd
    │    ├─ IP Tailscale:<porta>
    │    └─ IP da LAN:<porta>
    └─ Docker Compose (/srv/homelab)
         └─ containers publicados apenas em 127.0.0.1
```

### Componentes

- **Notebook (`homelab`)**: executa o Ubuntu Server, o Tailscale nativo, o Docker, o firewall, o dashboard LAN e todos os containers. É provisionado inteiramente pelo playbook `ansible/site.yml`.
- **Dashboard local**: página de status servida pelo próprio notebook em `http://<homelab_lan_ip>:8090`, restrita à rede local, sem socket na tailnet e sem exposição pela VPS.
- **Máquina controladora**: computador que roda o Ansible e guarda o clone deste repositório. O `inventory.yml` fica somente nela e não é versionado.
- **VPS Oracle (opcional)**: hospeda um Caddy com HTTPS público que encaminha requisições para o notebook pela tailnet. Os exemplos de Caddyfile, página de espera e ACL do Tailscale ficam em `docs/`.

### Como o acesso funciona

- **Containers em `127.0.0.1`**: as UIs dos serviços são publicadas apenas no loopback do notebook. Com exceção das portas de torrent do qBittorrent (`6881/tcp` e `6881/udp`, publicadas no IP Tailscale), nada fica acessível diretamente no Docker.
- **Sockets systemd**: para cada serviço, o Ansible cria `homelab-proxy-<serviço>.socket` e `homelab-proxy-<serviço>.service`. O socket escuta no **IP Tailscale** e, por padrão, também no **IP da LAN**. O serviço usa `systemd-socket-proxyd` para encaminhar conexões a `127.0.0.1:<porta>`.
- **Ativação sob demanda**: na primeira conexão de um serviço ocioso, o sistema inicia o container e aguarda a porta local responder. Depois de `homelab_idle_timeout` sem conexões, o proxy encerra; para serviços em `homelab_idle_services`, o container é parado. A próxima conexão o inicia novamente.
- **UFW**: a política de entrada é negar por padrão. O firewall libera SSH (rede local e `tailscale0`), DNS do Pi-hole na LAN (`53/tcp` e `53/udp`), DHCP do Pi-hole na LAN (`67/udp`, somente se habilitado), a porta TCP do dashboard na LAN (`homelab_dashboard_port`), as portas TCP dos serviços na LAN (`homelab_lan_cidr`) e todo o tráfego na interface `tailscale0`.
- **Acesso LAN**: todos os serviços respondem em `http://<homelab_lan_ip>:<porta>` para clientes da mesma rede local, sem passar por Tailscale ou Caddy. Serviços podem ser omitidos dessa exposição com `homelab_lan_exclude_services`. O dashboard fica em `http://<homelab_lan_ip>:8090` e também é exclusivo da LAN.
- **Segredos**: não ficam no repositório. São exportados como variáveis de ambiente na controladora durante a execução do playbook e gravados no servidor em `/srv/homelab/.env` com permissão `0600`.

## Serviços inclusos

Os valores padrão do projeto estão em `ansible/group_vars/homelab.yml`: usuário `red`, IP da LAN `192.168.2.101`, rede `192.168.2.0/24`, interface `enp2s0f1` e gateway `192.168.2.1`. Ajuste-os à sua rede antes de executar o playbook.

Todas as UIs respondem pelo hostname MagicDNS `homelab` na tailnet e pelo IP da LAN configurado (`http://192.168.2.101:<porta>` no padrão). O acesso via LAN é HTTP sem TLS e deve ser usado apenas na rede local.

| Serviço | Porta | Acesso pela tailnet | Acesso pela LAN | Para quando ocioso? | Função e dados |
|---|---:|---|---|---|---|
| Jellyfin | 8096 | `http://homelab:8096` | `http://192.168.2.101:8096` | sim | Media server; bibliotecas em `/data/media/movies` e `/data/media/tv`, cache em `cache/jellyfin` |
| Seerr | 5055 | `http://homelab:5055` | `http://192.168.2.101:5055` | sim | Pedidos de mídia; SQLite em `config/seerr` |
| Prowlarr | 9696 | `http://homelab:9696` | `http://192.168.2.101:9696` | não | Gerenciamento de indexadores |
| Jackett | 9117 | `http://homelab:9117` | `http://192.168.2.101:9117` | não | Proxy de indexadores Torznab/Newznab |
| Sonarr | 8989 | `http://homelab:8989` | `http://192.168.2.101:8989` | não | Séries; root folder `/data/media/tv` |
| Radarr | 7878 | `http://homelab:7878` | `http://192.168.2.101:7878` | não | Filmes; root folder `/data/media/movies` |
| Lidarr | 8686 | `http://homelab:8686` | `http://192.168.2.101:8686` | não | Música; root folder `/data/media/music` |
| Bazarr | 6767 | `http://homelab:6767` | `http://192.168.2.101:6767` | não | Legendas |
| qBittorrent | 8081 | `http://homelab:8081` | `http://192.168.2.101:8081` | não (padrão) | WebUI em 8081; torrent em `6881/tcp` e `6881/udp` direto no IP Tailscale; downloads em `/data/downloads` |
| Pi-hole | 8082 | `http://homelab:8082` | `http://192.168.2.101:8082` | não | DNS na LAN em `192.168.2.101:53`; DHCP desligado por padrão; upstreams `1.1.1.1` e `8.8.8.8` |
| Navidrome | 4533 | `http://homelab:4533` | `http://192.168.2.101:4533` | não | Servidor de música; lê `/data/media/music` somente leitura |
| Foundry VTT | 30000 | `http://homelab:30000` | `http://192.168.2.101:30000` | sim (se habilitado) | Profile `foundry`, opcional; requer licença e zip no cache local |

### Acesso pela LAN

Todos os serviços com socket systemd escutam também no IP da LAN (`homelab_lan_ip`), preservando a ativação sob demanda e o desligamento por ociosidade. O UFW libera somente a rede `homelab_lan_cidr`.

```yaml
homelab_lan_ip: 192.168.2.101
homelab_lan_cidr: 192.168.2.0/24
homelab_lan_exclude_services: []
```

- Para não expor um serviço na LAN, inclua o nome dele em `homelab_lan_exclude_services` (por exemplo, `[sonarr]`) e rode o playbook novamente.
- Para restringir o acesso a um único aparelho, altere `homelab_lan_cidr` para o IP desse aparelho com `/32` e rode o playbook. Se uma regra antiga do UFW já existir, remova-a com `sudo ufw status numbered` e `sudo ufw delete <número>`.
- Serviços novos adicionados a `homelab_service_ports` ganham automaticamente o `ListenStream` na LAN e a regra correspondente no UFW.
- No app do Jellyfin da TV, cadastre o servidor `http://<homelab_lan_ip>:8096` digitando a URL manualmente; a descoberta automática pode não funcionar por causa da rede Docker. O primeiro acesso após ociosidade aguarda o container iniciar; não há página de espera do Caddy nesse caminho.

### Dashboard local (somente LAN)

O playbook instala o `homelab-dashboard`, um painel próprio servido pelo notebook em **`http://192.168.2.101:8090`** (use o valor configurado em `homelab_lan_ip`). Ele escuta apenas no IP da LAN, não tem socket na tailnet e não é publicado pelo Caddy. A interface é responsiva (layout próprio para desktop e celular) e usa tema escuro.

- **Métricas do host**: uso de CPU (com modelo e temperatura do processador quando o servidor expõe sensores), memória RAM, armazenamento de `/srv/homelab` (ou `/` se o diretório não existir), tráfego de entrada e saída na interface `homelab_dashboard_lan_interface` (exibido em B/s, KB/s, MB/s ou GB/s conforme a velocidade), uptime, nome do sistema e relógio no fuso `homelab_timezone`.
- **Serviços**: lista os 12 serviços da stack com ícone, porta, função, status (`Ativo`, `Iniciando`, `Inativo` ou `Erro`), link para abrir a UI em `http://<homelab_lan_ip>:<porta>` e filtros por estado. O card do Foundry aparece como `Desativado` enquanto `homelab_foundry_enabled=false`.
- **Ações**: o menu de cada card oferece **Iniciar**, **Reiniciar** e **Parar**. Não existe ação de remover: a stack é declarativa em `compose.yml` e um container removido seria recriado pelo playbook. As ações usam o mesmo lock de `/run/homelab-on-demand.lock` dos scripts de ativação sob demanda e só aceitam containers listados em `homelab_service_ports`. Containers de serviços em `homelab_idle_services` continuam sujeitos ao coletor de ociosidade: se você iniciar um deles sem abrir a UI, o coletor pode pará-lo no próximo ciclo (a cada 5 minutos).
- **Idioma e ícones**: a interface alterna entre PT-BR e EN no navegador (preferência salva no `localStorage` local). CSS e JavaScript ficam embutidos no HTML, sem runtime externo (como Tailwind via CDN). Os ícones dos serviços são carregados por CDN do projeto [homarr-labs/dashboard-icons](https://github.com/homarr-labs/dashboard-icons) via jsDelivr (11 em SVG e o Foundry VTT em PNG), e a fonte Inter vem do Google Fonts. Sem acesso à internet no cliente, os ícones caem para a inicial do serviço e o restante do painel continua funcionando; a política de CSP do servidor permite apenas essas origens externas.
- **Sem login**: qualquer dispositivo autorizado em `homelab_lan_cidr` que abrir o endereço pode ver as métricas e controlar os containers. O UFW libera `homelab_dashboard_port/tcp` apenas para essa rede. Para restringir a um único aparelho, use o IP dele com `/32` em `homelab_lan_cidr` (veja [Acesso pela LAN](#acesso-pela-lan)) ou remova a regra correspondente no UFW. Nunca faça port forwarding dessa porta nem a exponha na VPS.
- **Backend**: o serviço `homelab-dashboard.service` executa `/usr/local/lib/homelab-dashboard/server.py`, lê `/etc/homelab-dashboard/config.json` e consulta a API local do Docker por `/var/run/docker.sock`. O frontend fica em `/usr/local/lib/homelab-dashboard/index.html`. A API responde em `GET /api/status` e aceita `POST /api/services/<serviço>/<start|stop|restart>` somente com o cabeçalho `X-Homelab-Dashboard: 1` e origem/host permitidos.

### Ativação sob demanda

As configurações padrão ficam em `ansible/group_vars/homelab.yml`:

```yaml
homelab_idle_stop_enabled: true
homelab_idle_timeout: 30min
homelab_idle_services:
  - jellyfin
  - seerr
  - foundry
```

Como funciona:

- Cada serviço tem `homelab-proxy-<serviço>.socket` (escuta no IP Tailscale e no IP da LAN) e `homelab-proxy-<serviço>.service` (executa `systemd-socket-proxyd --exit-idle-time=<timeout>` para `127.0.0.1:<porta>`).
- Na primeira conexão, o serviço chama `/usr/local/sbin/homelab-wake`, que inicia o container e aguarda a porta local responder. A conexão fica enfileirada no socket até o backend subir.
- Depois de `homelab_idle_timeout` sem conexões, o proxy encerra. Para serviços em `homelab_idle_services`, `ExecStopPost` executa `docker stop -t 20 <container>`.
- O timer `homelab-idle-gc.timer` executa `/usr/local/sbin/homelab-idle-gc` a cada 5 minutos e para containers de serviços sob demanda cujo proxy esteja inativo (por exemplo, após reboot ou atualização do Docker).
- O primeiro acesso após ociosidade pode levar alguns segundos. Conexões abertas (streaming do Jellyfin, WebSockets do Foundry, sessões de clientes) contam como uso e mantêm o serviço ligado.

Observações:

- O **qBittorrent** fica fora de `homelab_idle_services` por padrão: downloads e seeds ativos não aparecem como conexões na WebUI e seriam interrompidos. Se adicioná-lo à lista, torrents ativos param após o timeout.
- O **Pi-hole** deve ficar fora de `homelab_idle_services`: o DNS precisa responder o tempo todo (e o DHCP, se habilitado).
- Os **`*arr`**, o **Jackett** e o **Navidrome** ficam fora da lista para manter RSS, indexação, importação, monitoramento e sincronização ativos 24/7. Para economizar RAM, adicione os serviços desejados à lista e rode o playbook novamente.
- O **Foundry** só é incluído quando `homelab_foundry_enabled=true`; o tempo de espera dele é maior (`homelab_wake_timeout_overrides.foundry: 300` segundos).
- Para manter tudo sempre ligado, use `homelab_idle_stop_enabled: false` e rode o playbook novamente. Os sockets continuam existindo, mas os containers não são mais parados automaticamente.
- Para desligar um container específico até a próxima conexão, use `sudo docker stop <container>`; o socket continua escutando.

### Diretórios e hardlinks

```text
/srv/homelab/
├── compose.yml
├── .env                    # 0600; TS_IP, PUID/PGID, timezone, Foundry, Pi-hole
├── config/<serviço>/       # configs e bancos SQLite de cada serviço
├── cache/jellyfin/         # cache e transcodes do Jellyfin (/config/cache)
└── data/
    ├── downloads/          # qBittorrent salva aqui
    └── media/
        ├── movies/
        ├── tv/
        └── music/
```

Os containers `*arr` e o qBittorrent montam o mesmo diretório host `./data` como `/data`, então imports viram hardlinks instantâneos. Configure:

- **qBittorrent**: caminho padrão `/data/downloads`. Se habilitar pasta de incompletos, use um caminho dentro de `/data/downloads` (por exemplo `/data/downloads/incomplete`); `/downloads` não existe dentro do container.
- **Sonarr**: root folder `/data/media/tv`.
- **Radarr**: root folder `/data/media/movies`.
- **Lidarr**: root folder `/data/media/music`.
- **Jellyfin**: bibliotecas em `/data/media/movies` e `/data/media/tv`; cache/transcodes em `/config/cache`, persistido em `cache/jellyfin`. O dispositivo `/dev/dri` é passado ao container para aceleração por hardware.
- **Navidrome**: lê `/music` (o mesmo `data/media/music`, somente leitura) e usa `user: "${PUID}:${PGID}"`, pois a imagem oficial não usa `PUID`/`PGID`.

### Configuração inicial dos serviços

- **qBittorrent**: a senha temporária do usuário `admin` aparece nos logs do container na primeira inicialização (`sudo docker compose logs qbittorrent`). Troque-a na WebUI.
- **Seerr**: usa `config/seerr` e SQLite local. Se existir um diretório `config/jellyseerr`, o playbook renomeia para `config/seerr` e ajusta o dono para `1000:1000` (usuário `node` da imagem); a primeira subida do Seerr importa os dados automaticamente. Aceita banco externo via `DB_TYPE=postgres`/`DB_*`, mas o padrão é SQLite local.
- **Jackett**: acesse a UI para copiar a API key em **Configuração** e cadastrar os indexers. Para integrar com Prowlarr/Sonarr/Radarr/Lidarr na rede Docker, use `http://jackett:9117` e a API key gerada.
- **Lidarr e Navidrome**: não têm integração por API; compartilham `/data/media/music`. O Lidarr baixa e organiza os arquivos; o Navidrome lê a mesma pasta e detecta novos arquivos ao iniciar ou no próximo scan da biblioteca. Use a UI do Navidrome para disparar um scan manual.
- **Integrações internas**: para containers sempre ligados (`*arr` entre si e com qBittorrent/Jackett), use os nomes internos (`http://sonarr:8989`, `http://lidarr:8686`, `http://prowlarr:9696`, `http://jackett:9117`, `http://radarr:7878`, `http://qbittorrent:8081`). Se o destino estiver em `homelab_idle_services`, use o endereço da tailnet (`http://homelab:<porta>` ou `http://<TS_IP>:<porta>`), pois chamadas diretas entre containers não passam pelo socket systemd e não acordam o serviço. Em ambos os casos, o hostname ou IP usado precisa estar em **Settings → General → Host → Allowed Hosts** do app de destino (por exemplo, `lidarr` no Lidarr e `prowlarr` no Prowlarr), além de `homelab`, do IP Tailscale e do IP da LAN. O playbook não altera `config/<serviço>/config.xml`.

### Pi-hole (DNS na LAN)

O Pi-hole roda com `network_mode: host`. O FTL escuta DNS somente na interface da LAN (`homelab_pihole_lan_interface`, padrão `enp2s0f1`, com `dns.interface` e `dns.listeningMode=BIND`), sem escutar no IP Tailscale. A UI fica em `127.0.0.1:8082` e é exposta pelo socket systemd em `${TS_IP}:8082` e em `<homelab_lan_ip>:8082`. O `systemd-resolved` do notebook continua sendo o resolver local do host (upstreams `1.1.1.1` e `8.8.8.8`), então uma falha do Pi-hole não deixa o servidor sem DNS.

**O DHCP do Pi-hole fica desligado por padrão** (`homelab_pihole_dhcp_enabled: false`) para evitar dois servidores DHCP na mesma LAN. Para usar o Pi-hole nos clientes:

- Configure manualmente `<homelab_lan_ip>` como servidor DNS em cada cliente que deve usar o Pi-hole (computadores, celulares, TVs etc.). Se o roteador permitir DNS personalizado por dispositivo ou reserva DHCP, use esse campo. Clientes sem essa configuração continuam usando o DNS do roteador.
- Em clientes que aceitam dois DNS, o Pi-hole pode ser o primário e um DNS externo (por exemplo `1.1.1.1`) o secundário; porém alguns clientes usam o secundário diretamente e podem escapar do bloqueio.
- O DHCP IPv6 e o NTP do container ficam desativados. Se o roteador anunciar DNS IPv6 via RA, clientes com IPv6 podem ignorar o IPv4 do Pi-hole; desative o anúncio de DNS IPv6 no roteador se possível.
- A senha da UI/API vem de `PIHOLE_ADMIN_PASSWORD` (mínimo 8 caracteres), exportada antes do playbook e gravada em `/srv/homelab/.env` (`0600`). O playbook não sobrescreve `config/pihole/pihole.toml`: listas de bloqueio, DNS locais e outros ajustes feitos na UI persistem. Parâmetros definidos por variáveis `FTLCONF_*` no compose ficam somente leitura na UI; edite `ansible/group_vars/homelab.yml` e rode o playbook novamente.
- O UFW libera `53/tcp` e `53/udp` somente para `homelab_pihole_lan_cidr`. Não faça port forwarding de 53 ou 8082.
- Clientes configurados exclusivamente com o Pi-hole ficam sem DNS se o notebook ou o container cair; mantenha um DNS secundário ou volte temporariamente para o DNS do roteador. O container usa `restart: unless-stopped` e não está em `homelab_idle_services`.

Para habilitar o DHCP no futuro, desligue o DHCP do roteador, defina `homelab_pihole_dhcp_enabled: true` em `ansible/group_vars/homelab.yml` (faixa padrão `192.168.2.150–192.168.2.240`, gateway `192.168.2.1`, lease `24h`), ajuste os valores à sua rede e rode o playbook novamente. O UFW também liberará `67/udp` na interface da LAN.

### Foundry VTT (opcional)

O Foundry exige licença, consome cerca de 1 GB de RAM e por isso fica no profile `foundry`, desativado por padrão. A imagem fica fixa em `ghcr.io/felddy/foundryvtt:14.371` (`homelab_foundry_version`) e a distribuição é instalada a partir do cache local, sem guardar usuário/senha da conta foundryvtt.com.

**Primeira instalação**

1. Entre em [foundryvtt.com → Purchased Software Licenses](https://foundryvtt.com/me/licenses), escolha o sistema operacional **Node.js** e baixe o zip da versão **14.371**.
2. Renomeie o arquivo para `foundryvtt-14.371.zip` e copie-o para o servidor. O nome precisa ser exatamente esse, pois o container procura `container_cache/foundryvtt-<FOUNDRY_VERSION>.zip`:
   ```bash
   ssh red@192.168.2.101 'mkdir -p /srv/homelab/config/foundry/container_cache'
   scp foundryvtt-14.371.zip red@192.168.2.101:/srv/homelab/config/foundry/container_cache/foundryvtt-14.371.zip
   ```
3. Exporte a chave administrativa da UI e a license key completa na controladora (veja também [Exportar os segredos](#6-exportar-os-segredos)) e rode o playbook:
   ```bash
   cd ~/homelab/ansible
   export FOUNDRY_ADMIN_KEY='sua-chave-admin'
   export FOUNDRY_LICENSE_KEY='sua-licenca-completa'
   export FOUNDRY_HOSTNAME=foundry.example.com      # opcional, para HTTPS via Caddy
   export FOUNDRY_PROXY_SSL=true                    # opcional, junto com o anterior
   export FOUNDRY_PROXY_PORT=443                    # padrão com proxy SSL; ajuste se o Caddy usar outra porta
   ansible-playbook site.yml --ask-become-pass -e homelab_foundry_enabled=true
   ```

- `FOUNDRY_ADMIN_KEY` é a senha administrativa do Foundry; `FOUNDRY_LICENSE_KEY` é a licença da conta. Não são necessários `FOUNDRY_USERNAME` nem `FOUNDRY_PASSWORD`.
- O playbook falha antes de subir o container se a license key estiver incompleta ou se o zip `foundryvtt-14.371.zip` não existir no cache local.
- No primeiro start, o container instala o Foundry a partir do zip e grava a licença em `config/foundry/Config/license.json`. Depois disso, parar e iniciar o container sob demanda não precisa baixar nada novamente.
- O diretório `config/foundry/container_cache/` precisa ser mantido no servidor; o zip também é preservado ali para reinstalações e conferência de versão.
- A versão é fixa de propósito: `homelab_foundry_version` define a tag da imagem, `FOUNDRY_VERSION` dentro do container e o nome esperado do zip. Para atualizar o Foundry, altere `homelab_foundry_version` em `ansible/group_vars/homelab.yml`, baixe o zip correspondente com esse nome para o cache e rode o playbook novamente.
- O container exige `hostname: foundry` fixo porque a licença é vinculada a ele. As opções do Foundry (`options.json`) são regeneradas a cada start a partir das variáveis do `.env`; alterações feitas na UI de configuração para opções de servidor não persistem.
- Para acesso via Caddy com HTTPS, exporte `FOUNDRY_HOSTNAME`, `FOUNDRY_PROXY_SSL=true` e, se o Caddy escutar em outra porta pública, `FOUNDRY_PROXY_PORT` (o padrão com proxy SSL é `443`).
- O socket `homelab-proxy-foundry.socket` (`TS_IP:30000` e IP da LAN) só é criado quando `homelab_foundry_enabled=true`. Por isso, se editar os segredos manualmente em `/srv/homelab/.env`, rode o playbook com essa variável em vez de apenas `docker compose --profile foundry up -d`; sem o socket, o container fica acessível só em `127.0.0.1:30000`.
- Ao desativar o profile, o playbook para e remove as unidades do Foundry.
- Expor o Foundry publicamente é menos seguro; se não precisar, remova o bloco correspondente do Caddyfile.

## Instalação passo a passo

### 1. Pré-requisitos

1. **Ubuntu Server** instalado no notebook com o pacote **OpenSSH Server** habilitado e um IP fixo na LAN (veja [Instalar o Ubuntu Server e definir IP fixo](#2-instalar-o-ubuntu-server-e-definir-ip-fixo)).
2. Acesso SSH da máquina controladora ao notebook pela LAN, com um usuário existente que tenha `sudo` (o padrão do projeto é `red`).
3. **Ansible** (`ansible-core` 2.14+) **na controladora**, não no notebook. Exemplo com venv:
   ```bash
   python3 -m venv ~/.venvs/ansible
   source ~/.venvs/ansible/bin/activate
   pip install 'ansible-core>=2.14'
   ansible --version
   ```
   Ative o venv (`source ~/.venvs/ansible/bin/activate`) em cada terminal antes de executar comandos `ansible-*`, ou instale via `pipx`/pacote da distribuição.
4. **Auth key do Tailscale** (recomendado):
   - Console do Tailscale → Settings → Keys → Generate auth key.
   - Marque **Reusable** e associe uma tag, por exemplo `tag:homelab`.
   - Configure `tagOwners`, `grants` e a regra `ssh` conforme `docs/tailscale-acl.example.hujson` (troque `you@example.com` pelo seu login).
5. **Opcional — VPS Oracle + Caddy**: domínio, acesso à VPS, Caddy com o módulo DNS da Cloudflare e `CLOUDFLARE_API_TOKEN`. Veja [Exposição pública opcional](#exposição-pública-opcional-caddy-na-oracle).

### 2. Instalar o Ubuntu Server e definir IP fixo

Na tela de rede do instalador (**Network connections**), selecione a interface conectada à LAN (ex.: `eno1`, `enp...` ou `eth0`) → **Edit IPv4** → método **Manual** e preencha:

| Campo | O que informar | Exemplo |
|---|---|---|
| **Subnet** | A rede em notação CIDR, com a máscara no final — **não** é o IP do notebook. Redes domésticas normalmente usam `/24` (máscara `255.255.255.0`). | `192.168.0.0/24` |
| **Address** | O IP fixo escolhido para o notebook, dentro dessa rede e fora do intervalo DHCP do roteador (ou reservado no DHCP). Não pode estar em uso por outro aparelho; use o mesmo valor em `ansible_host` no `inventory.yml` e em `homelab_lan_ip`. | `192.168.0.50` |
| **Gateway** | O IP do roteador na LAN. | `192.168.0.1` |
| **Name servers** | Servidores DNS separados por vírgula. Pode usar o próprio roteador ou DNS públicos; o Tailscale/MagicDNS será configurado depois pelo playbook. | `1.1.1.1, 8.8.8.8` |
| **Search domains** | Domínio local usado para resolver nomes curtos. Em rede doméstica normalmente deixe **em branco**. | *(vazio)* |

Exemplo preenchido para uma rede `192.168.0.0/24` com roteador em `192.168.0.1`:

```text
Subnet:         192.168.0.0/24
Address:        192.168.0.50
Gateway:        192.168.0.1
Name servers:   1.1.1.1, 8.8.8.8
Search domains: (deixe vazio)
```

Ajuste conforme o seu roteador: por exemplo, se o gateway for `192.168.15.1`, use `Subnet: 192.168.15.0/24` e `Address: 192.168.15.50`. Se não souber o gateway/DNS, consulte no roteador ou em outro computador da rede (`ip route` mostra a linha `default via ...`; `resolvectl status` ou `cat /etc/resolv.conf` mostra os DNS). Salve, confirme a tela de revisão e conclua a instalação. Depois valide no notebook com `ip -4 addr show`, `ip route` e `resolvectl status`.

Anote também o nome da interface de rede (por exemplo `enp2s0f1`): ele será usado em `homelab_pihole_lan_interface`. Se o instalador não tiver habilitado o OpenSSH Server, rode no console local:

```bash
sudo apt update && sudo apt install -y openssh-server
```

### 3. Preparar a máquina controladora

Com o venv do Ansible ativo (se optou por venv), clone o repositório onde preferir e instale as collections. Os exemplos assumem o clone em `~/homelab`; ajuste os caminhos se escolher outro local:

```bash
git clone <URL-DO-REPOSITORIO> ~/homelab
cd ~/homelab
ansible-galaxy collection install -r ansible/requirements.yml
```

Se o Galaxy retornar `HTTP Code: 503, Message: Service Unavailable`, instale as collections diretamente dos repositórios oficiais no GitHub (com `ansible-core` 2.19+):

```bash
ansible-galaxy collection install --no-deps \
  'git+https://github.com/ansible-collections/ansible.posix.git,2.2.2' \
  'git+https://github.com/ansible-collections/community.general.git,14.1.0'
```

Configure o acesso SSH por chave à controladora antes do primeiro playbook. Se ainda não tiver uma chave `ed25519`:

```bash
# Gere somente se ainda não existir ~/.ssh/id_ed25519 ou ~/.ssh/id_ed25519.pub
ssh-keygen -t ed25519
ssh-copy-id -i ~/.ssh/id_ed25519.pub <usuario>@<IP_DA_LAN>
ssh <usuario>@<IP_DA_LAN> true   # deve entrar sem pedir senha e registrar a host key
```

Troque `<usuario>` e `<IP_DA_LAN>` pelo usuário e IP do notebook. Se usar outra chave, ajuste `ansible_ssh_private_key_file` no `inventory.yml` e exporte `HOMELAB_SSH_PUBKEY="$(cat ~/.ssh/sua_chave.pub)"` antes de rodar o playbook.

### 4. Configurar o inventário

Dentro de `ansible/` (onde está o `ansible.cfg`, que aponta para `inventory.yml`):

```bash
cd ~/homelab/ansible
cp inventory.example.yml inventory.yml
```

Edite `inventory.yml` com o IP atual do notebook na LAN e o usuário existente com `sudo`:

```yaml
all:
  children:
    homelab:
      hosts:
        homelab:
          ansible_host: 192.168.0.50   # IP do Ubuntu Server na LAN
          ansible_user: red
          # ansible_ssh_private_key_file: ~/.ssh/id_ed25519
```

`inventory.yml` não é versionado (está no `.gitignore`) e contém dados específicos do seu ambiente. Se o notebook já estiver acessível pela tailnet, `ansible_host` também pode ser o IP Tailscale (`100.x.y.z`) ou `homelab` (MagicDNS); na primeira execução, use o IP da LAN.

### 5. Revisar as variáveis

Edite `ansible/group_vars/homelab.yml` conforme a sua rede e preferências. Principais variáveis:

| Variável | Descrição | Padrão |
|---|---|---|
| `homelab_hostname` | Hostname do servidor (também usado no MagicDNS) | `homelab` |
| `homelab_user` | Usuário administrador existente no Ubuntu | `red` |
| `homelab_timezone` | Fuso horário | `America/Fortaleza` |
| `homelab_lan_ip` | IP fixo do notebook na LAN; todos os serviços e o dashboard escutam nele | `192.168.2.101` |
| `homelab_lan_cidr` | Rede autorizada no UFW para os serviços, o dashboard e o DNS | `192.168.2.0/24` |
| `homelab_lan_exclude_services` | Serviços que não devem escutar na LAN (o dashboard não é afetado) | `[]` |
| `homelab_dashboard_port` | Porta TCP do dashboard local, somente no IP da LAN | `8090` |
| `homelab_dashboard_lan_interface` | Interface da LAN usada para medir o tráfego no dashboard | `{{ homelab_pihole_lan_interface }}` |
| `homelab_dashboard_location_label` | Rótulo exibido ao lado do relógio no dashboard | `Fortaleza (BRT)` |
| `homelab_puid` / `homelab_pgid` | UID/GID dos containers (confira com `id` no servidor) | `1000` / `1000` |
| `homelab_pihole_lan_interface` | Interface da LAN usada pelo Pi-hole | `enp2s0f1` |
| `homelab_pihole_lan_cidr` | Rede do DNS/DHCP do Pi-hole | `{{ homelab_lan_cidr }}` |
| `homelab_pihole_gateway` / `homelab_pihole_netmask` | Gateway e máscara da LAN | `192.168.2.1` / `255.255.255.0` |
| `homelab_pihole_upstreams` | Upstreams DNS do Pi-hole | `1.1.1.1`, `8.8.8.8` |
| `homelab_pihole_dhcp_enabled` | Ativa o DHCP do Pi-hole | `false` |
| `homelab_pihole_dhcp_start` / `homelab_pihole_dhcp_end` | Faixa DHCP (se habilitado) | `192.168.2.150` / `192.168.2.240` |
| `homelab_idle_stop_enabled` | Liga a parada de containers ociosos | `true` |
| `homelab_idle_timeout` | Tempo sem conexões antes de encerrar o proxy | `30min` |
| `homelab_idle_services` | Serviços que param quando ociosos | `jellyfin`, `seerr`, `foundry` |
| `homelab_service_ports` | Portas TCP das UIs (geram sockets e regras UFW) | veja o arquivo |
| `homelab_foundry_version` | Versão fixa do Foundry (tag da imagem, `FOUNDRY_VERSION` e zip do cache) | `14.371` |
| `homelab_foundry_enabled` | Ativa o profile opcional do Foundry | `false` |
| `homelab_ssh_allowed_cidrs` | Origens permitidas para SSH nativo | LAN RFC1918 + CGNAT Tailscale |
| `homelab_ssh_public_keys` | Chaves públicas instaladas no servidor | `~/.ssh/id_ed25519.pub`, `~/.ssh/redlinux_key.pub` (se existirem) e `HOMELAB_SSH_PUBKEY` |
| `tailscale_auth_key` | Lida de `TAILSCALE_AUTHKEY` no ambiente | vazio |

Observações:

- O playbook instala as chaves declaradas em `homelab_ssh_public_keys`. Se você conectou com outra chave, garanta que ela esteja nessa lista ou exporte `HOMELAB_SSH_PUBKEY`. O `sshd` só desativa login por senha quando há pelo menos uma chave instalada.
- Para restringir o SSH nativo somente à tailnet depois de validar o acesso, remova as faixas RFC1918 de `homelab_ssh_allowed_cidrs` e rode o playbook. A UFW sempre libera SSH na LAN para não cortar a conexão do Ansible durante a primeira execução.
- Se o IP do notebook mudar, atualize `ansible_host` no `inventory.yml` e `homelab_lan_ip`/`homelab_lan_cidr` (e valores relacionados do Pi-hole) em `group_vars/homelab.yml`. O dashboard só sobe se `homelab_lan_ip` existir em uma interface do notebook; reaplique o playbook depois da mudança.

### 6. Exportar os segredos

Na controladora, no mesmo terminal (com o venv ativo, se aplicável), exporte os segredos. Eles ficam apenas no ambiente de execução e em `/srv/homelab/.env` no servidor, com permissão `0600`:

```bash
export TAILSCALE_AUTHKEY=tskey-auth-xxxxxxxxxxxx
export PIHOLE_ADMIN_PASSWORD='uma-senha-forte'   # obrigatória; mínimo 8 caracteres

# Opcional, só se for ativar o Foundry:
export FOUNDRY_ADMIN_KEY='uma-chave-admin-forte'
export FOUNDRY_LICENSE_KEY='sua-licenca-completa'
export FOUNDRY_HOSTNAME=foundry.example.com      # opcional, para HTTPS via Caddy
export FOUNDRY_PROXY_SSL=true                    # opcional, junto com o anterior
export FOUNDRY_PROXY_PORT=443                    # padrão com proxy SSL; ajuste se o Caddy usar outra porta
```

- `PIHOLE_ADMIN_PASSWORD` é obrigatória em **toda** execução do playbook (para o `.env` continuar consistente); exporte-a novamente antes de reaplicar alterações.
- Para o Foundry, a distribuição `foundryvtt-14.371.zip` precisa estar em `/srv/homelab/config/foundry/container_cache/` no servidor (veja [Foundry VTT](#foundry-vtt-opcional)). Não há usuário/senha da conta Foundry no `.env`.
- `TAILSCALE_AUTHKEY` só é necessária para conectar o notebook na primeira vez (ou se ele ainda não estiver conectado). O playbook falha com uma mensagem clara se o Tailscale precisar de login sem auth key.
- Nunca commite valores reais; o repositório só contém variáveis lidas do ambiente.

### 7. Executar o playbook

Do diretório `ansible/` do clone na controladora:

```bash
cd ~/homelab/ansible
ansible-playbook site.yml --ask-become-pass
```

O `--ask-become-pass` (ou `-K`) solicita a senha do `sudo` no notebook, usada para executar as tarefas como root; não é a senha do SSH. Se o usuário remoto tiver `sudo` sem senha, a opção pode ser omitida. Para diagnosticar a conexão, use `ansible all -i inventory.yml -m ansible.builtin.ping` ou adicione `-vvv` ao playbook.

Depois da primeira execução, reinicie o notebook (`sudo reboot`) para aplicar a configuração do `systemd-logind` (tampa/suspensão) e o grupo `docker` no login do usuário.

Se o notebook foi reinstalado e o mesmo IP pertence agora a outra máquina, remova a host key antiga:

```bash
ssh-keygen -R <IP_DA_LAN>
```

### 8. O que o playbook faz

- Instala pacotes base (`openssh-server`, `ufw`, `zram-tools`, `smartmontools`, `unattended-upgrades`, `rsync`, `tzdata`).
- Configura timezone, hostname e `/etc/hosts`.
- Instala e configura o **OpenSSH** com as chaves públicas no drop-in `00-homelab.conf` (que tem precedência sobre `50-cloud-init.conf`), desativa login root e senha quando há chave instalada, e mantém o serviço habilitado.
- Instala o **Tailscale nativo** pelo repositório oficial, habilita `tailscaled`, conecta com `tailscale up --hostname=<hostname> --ssh` e obtém o IP Tailscale.
- Configura **zram**, swapfile de 2 GB, sysctl, atualizações automáticas de segurança e `smartd`.
- Configura o notebook para não suspender com a tampa fechada nem por inatividade.
- Instala o **Docker** pelo repositório oficial no formato DEB822, com `docker-buildx-plugin`, log rotation e `live-restore`, e adiciona o usuário ao grupo `docker`.
- Cria `/srv/homelab/{config,cache,data}` com os diretórios de todos os serviços, incluindo `config/foundry/container_cache`; se existir `config/jellyseerr`, renomeia para `config/seerr` e ajusta o dono para `1000:1000`.
- Gera `/srv/homelab/compose.yml` e `/srv/homelab/.env` (`0600`) com `TS_IP`, PUID/PGID, timezone, versão e segredos do Foundry e configuração/senha do Pi-hole.
- Sobe a stack com `docker compose up -d --remove-orphans` (adicionando `--profile foundry` quando `homelab_foundry_enabled=true`, após validar a license key e o zip do Foundry no cache local).
- Instala `/usr/local/sbin/homelab-wake`, `/usr/local/sbin/homelab-idle-gc`, as unidades `homelab-proxy-<serviço>.socket`/`.service` e o timer `homelab-idle-gc.timer`; habilita os sockets no IP Tailscale e no IP da LAN. Sockets alterados são reiniciados para aplicar novos endereços.
- Instala o dashboard local em `/usr/local/lib/homelab-dashboard/{server.py,index.html}` e `/etc/homelab-dashboard/config.json`, habilita `homelab-dashboard.service` e reinicia o serviço quando backend, frontend ou configuração mudam.
- Para containers de serviços em `homelab_idle_services` que estejam ociosos após o deploy, e configura o timer para rodar a cada 5 minutos.
- Habilita **UFW** negando entrada por padrão, liberando SSH na LAN (RFC1918) e na interface `tailscale0`, DNS do Pi-hole (`53/tcp` e `53/udp`), DHCP (`67/udp`) quando habilitado, a porta TCP do dashboard e as portas TCP dos serviços expostos na LAN (`homelab_lan_cidr`).

### 9. Acessar o servidor

Com o playbook concluído, o servidor é acessível por SSH:

```bash
# Pela LAN
ssh <usuario>@<IP_DA_LAN>

# Pela tailnet (IP Tailscale ou MagicDNS)
ssh <usuario>@<TS_IP>
ssh <usuario>@homelab

# Tailscale SSH (requer a regra "ssh" na policy; veja docs/tailscale-acl.example.hujson)
tailscale ssh <usuario>@homelab
```

Exemplo de `~/.ssh/config` na controladora:

```sshconfig
Host homelab
    HostName homelab          # ou o IP 100.x.y.z
    User red
    # IdentityFile ~/.ssh/id_ed25519
```

Se o cliente não estiver na tailnet, é possível acessar um serviço pela LAN com túnel SSH, usando o IP Tailscale do notebook como destino do encaminhamento:

```bash
TS_IP=$(ssh <usuario>@<IP_DA_LAN> "tailscale ip -4")
ssh -N -L 8081:${TS_IP}:8081 <usuario>@<IP_DA_LAN>
# Em outro terminal: http://localhost:8081
```

Para mais portas, adicione outros `-L` (ex.: `-L 8096:${TS_IP}:8096 -L 5055:${TS_IP}:5055`). Use o IP Tailscale no destino, **não** `homelab`: no próprio notebook o `/etc/hosts` resolve `homelab` para `127.0.1.1`, que não é onde os sockets escutam. O encaminhamento para `${TS_IP}` também acorda containers sob demanda.

### 10. Primeiros acessos

1. Abra o dashboard local em `http://<IP_DA_LAN>:8090` para acompanhar as métricas do notebook e o status dos containers.
2. Abra as UIs pela tailnet (`http://homelab:<porta>`) ou pela LAN (`http://<IP_DA_LAN>:<porta>`). No primeiro acesso a um serviço ocioso, aguarde alguns segundos enquanto o container inicia.
3. Defina as senhas e configurações iniciais de cada serviço. Para o qBittorrent, pegue a senha temporária do `admin` nos logs do container.
4. Cadastre as bibliotecas no Jellyfin (`/data/media/movies` e `/data/media/tv`) e os root folders nos `*arr`.
5. Em **Settings → General → Host → Allowed Hosts** de cada app `*arr`, inclua os hostnames internos que ele receberá (por exemplo `lidarr`, `prowlarr`) e os acessos usados (`homelab`, IP Tailscale, IP da LAN).
6. Configure o qBittorrent com `/data/downloads` (e `/data/downloads/incomplete` se usar pasta de incompletos) e os download clients nos `*arr` apontando para `qbittorrent:8081`.
7. No Pi-hole, configure listas de bloqueio conforme preferir. Nos clientes, aponte o DNS para `<homelab_lan_ip>` (o DHCP do Pi-hole está desligado por padrão).
8. Para o Jellyfin na TV, cadastre manualmente `http://<homelab_lan_ip>:8096`.

### 11. Reaplicar alterações e atualizar imagens

Alterações em `group_vars/`, templates, `compose.yml`, `site.yml` ou nos arquivos do dashboard (`ansible/files/homelab-dashboard.py`, `ansible/files/dashboard/index.html`, `ansible/files/homelab-dashboard.service`, `ansible/templates/homelab-dashboard-config.json.j2`) devem ser feitas no clone da controladora. Faça `git pull` se usar um repositório remoto, ative o venv, exporte novamente `PIHOLE_ADMIN_PASSWORD` (e segredos do Foundry, se usar) e rode:

```bash
cd ~/homelab/ansible
ansible-playbook site.yml --ask-become-pass

# Para ativar o Foundry no rerun
ansible-playbook site.yml --ask-become-pass -e homelab_foundry_enabled=true
```

O playbook é idempotente. Para atualizar as imagens dos containers, faça no notebook:

```bash
cd /srv/homelab
sudo docker compose pull && sudo docker compose up -d --remove-orphans

# Se o Foundry estiver habilitado
sudo docker compose --profile foundry pull
sudo docker compose --profile foundry up -d --remove-orphans
```

O `pull` do Foundry respeita a versão fixa `14.371`; para trocar de versão, siga o procedimento da seção [Foundry VTT](#foundry-vtt-opcional) (atualize `homelab_foundry_version` e o zip do cache antes de reaplicar o playbook). Depois de `pull`/`up`, os containers de serviços sob demanda podem subir para atualizar. Rode `sudo systemctl start homelab-idle-gc.service` ou aguarde o timer para pará-los novamente.

## Operação e manutenção

No notebook (via SSH):

```bash
cd /srv/homelab

# Containers e logs
sudo docker compose ps
sudo docker compose logs -f jellyfin
sudo docker compose logs qbittorrent   # senha temporária inicial do admin

# Diagnóstico da ativação sob demanda
systemctl list-units 'homelab-proxy-*' --all
systemctl status homelab-proxy-jellyfin.socket
journalctl -u homelab-proxy-jellyfin.service -f
systemctl list-timers homelab-idle-gc.timer
sudo systemctl start homelab-idle-gc.service   # forçar coleta de ociosos agora

# Diagnóstico do dashboard LAN
systemctl status homelab-dashboard.service
journalctl -u homelab-dashboard.service -f
curl -s http://<homelab_lan_ip>:8090/api/status | python3 -m json.tool
```

- `sudo docker compose ps` pode mostrar containers `Exited` para serviços ociosos: é o comportamento esperado. Acessar a URL correspondente religa o container pelo socket.
- Para trocar a senha do Pi-hole, exporte o novo valor em `PIHOLE_ADMIN_PASSWORD`, rode o playbook novamente e reinicie o container do Pi-hole se necessário (`sudo docker compose restart pihole`). O playbook valida que a senha tenha no mínimo 8 caracteres.

### Backup

Sugestão usando `restic` para enviar os dados para um destino via SSH/Tailscale (exemplo com um servidor de backup; ajuste o repositório e as credenciais):

```bash
cd /srv/homelab
sudo docker compose stop seerr
restic -r sftp:backup-server:/srv/backups/homelab backup \
  /srv/homelab/compose.yml /srv/homelab/.env /srv/homelab/config
sudo docker compose start seerr
```

- Não é necessário fazer backup de `/srv/homelab/cache` (transcodes/cache do Jellyfin) nem de `/srv/homelab/data` (mídia), salvo se quiser uma cópia separada da mídia.
- Para configs com SQLite (`*arr`, Bazarr, Navidrome, Pi-hole), pare os containers ou use snapshot/backup consistente do SQLite antes de copiar.
- Para o Pi-hole, prefira `sqlite3 /srv/homelab/config/pihole/gravity.db ".backup ..."` (e o equivalente para `pihole-FTL.db`) ou aceite uma breve queda de DNS (e de DHCP, se habilitado) ao parar o container.

## Exposição pública opcional (Caddy na Oracle)

O arquivo `docs/Caddyfile.example` traz um exemplo de Caddyfile para uma VPS Oracle expor alguns serviços via HTTPS público usando a tailnet (Jellyfin, Seerr, Navidrome e Foundry). Ele usa os domínios de exemplo `example.com` e `admin@example.com`; substitua-os pelo seu domínio e e-mail. O hostname `homelab` é o MagicDNS do notebook; se o Caddy da VPS não resolver MagicDNS, troque `homelab` pelo IP Tailscale (`TS_IP` em `/srv/homelab/.env` ou `tailscale ip -4` no notebook). O dashboard local **não** faz parte desse Caddyfile: ele é servido apenas na LAN.

- O Caddyfile de exemplo usa `acme_dns cloudflare`; a instância do Caddy precisa do módulo DNS da Cloudflare e da variável `CLOUDFLARE_API_TOKEN` no ambiente do serviço.
- Copie a página de espera para a VPS junto com o Caddyfile:
  ```bash
  sudo mkdir -p /var/www/wake
  sudo cp docs/wake/index.html /var/www/wake/index.html
  sudo chmod 0755 /var/www/wake && sudo chmod 0644 /var/www/wake/index.html
  ```
  Se o Caddy na VPS rodar em container, monte esse diretório no container no mesmo caminho (`/var/www/wake`).
- A página de espera é um HTML autocontido (CSS/JS inline, sem CDN). Para serviços cujo container pode estar ocioso (`Jellyfin`, `Seerr`, `Navidrome` e `Foundry`), os sites usam `dial_timeout 3s` e `response_header_timeout 3s` no `reverse_proxy` e o bloco `handle_errors 502 503 504 { import wake_page }`. Quando o backend não responde a tempo, o Caddy serve a página com HTTP 200, `Cache-Control: no-store`, `Retry-After: 2` e `X-Homelab-Waking: 1`; o JS consulta a URL a cada 2 segundos e recarrega quando o app responder (desiste após 150 s, ou 330 s para o Foundry).
- O `handle_errors 502 503 504` trata apenas erros de conexão/timeout do `reverse_proxy`; respostas 4xx/5xx do próprio serviço passam direto.
- O Jellyfin é publicado no exemplo em subdomínio próprio (`jellyfin.example.com`). Um subcaminho (`/jellyfin*`) pode não carregar os assets sem configurar o Base URL do Jellyfin; se preferir subcaminho, use `handle_path` e ajuste o Base URL no Jellyfin.
- Para o Foundry em HTTPS, exporte `FOUNDRY_HOSTNAME=foundry.example.com`, `FOUNDRY_PROXY_SSL=true` e `FOUNDRY_PROXY_PORT=443` antes de rodar o playbook (o `.env` e o compose repassam as variáveis ao container) e recrie o container.
- O dashboard fica somente na LAN em `http://<homelab_lan_ip>:8090`; não o publique no Caddy.
- Valide e recarregue após editar (`caddy validate --config /etc/caddy/Caddyfile` e `sudo systemctl reload caddy`, ou o equivalente do seu container).
- Se o Caddy rodar em container, ele precisa alcançar a tailnet (o mais simples é `network_mode: host`).
- **Segurança**: não exponha publicamente os painéis do `*arr`, qBittorrent, Prowlarr, Jackett ou Pi-hole; acesse-os somente pela tailnet ou LAN. Exponha apenas o necessário (por exemplo, Jellyfin/Seerr) e avalie se o Foundry público faz sentido.
- A ACL de exemplo em `docs/tailscale-acl.example.hujson` usa a sintaxe atual de `grants` + regra `ssh`: a VPS (`tag:oracle`) acessa apenas as portas necessárias do notebook (`tag:homelab`), e membros da tailnet acessam as UIs e o SSH.

## Dicas de hardware e desempenho

Esta seção reúne sugestões para quem for montar ou melhorar o hardware; nada aqui é obrigatório para o funcionamento do playbook.

- **Configuração de referência**: notebook Positivo Stilo XC7660 com Intel i3-6006U, 4 GB de RAM, HD de 5400 RPM e GPU Intel HD 520. O playbook já aplica `zram` (50% da RAM), swapfile de 2 GB, `mem_limit` nos containers, rotação de logs e `live-restore` do Docker para tornar essa configuração viável.
- **Memória RAM**: 4 GB é apertado para toda a stack. Se for possível, faça upgrade para **8–16 GB** (SODIMM DDR4 compatível; confirme o limite da placa).
- **Armazenamento**: coloque um **SSD** (SATA ou M.2, se houver slot) para o SO, Docker, configs e bancos SQLite; mantenha o HD para mídia.
- **Jellyfin**: prefira **direct play** (arquivos 1080p H.264/AAC). A GPU HD 520 (Skylake) faz QuickSync de H.264 e HEVC 8-bit, mas não de HEVC 10-bit; a CPU não aguenta transcodificação pesada. O container LinuxServer usa `/dev/dri` e ajusta automaticamente as permissões do usuário interno `abc`; a imagem oficial exigiria `group_add` com o GID do grupo `render` (`getent group render`).
- **Notebook como servidor**: o playbook ignora a tampa fechada e mascara os alvos de suspensão/hibernação. A bateria funciona como uma espécie de UPS para quedas curtas de energia. Mantenha o notebook ventilado e limpe poeira da ventoinha periodicamente.
- **Saúde do disco**: o playbook habilita o `smartd`; monitore os discos com `sudo smartctl -a /dev/sda` (ajuste o dispositivo) e faça backup das configs regularmente.

## Troubleshooting

- **Ansible não encontra `inventory.yml`, módulos `community.general` ou comandos `ansible-*`:** rode os comandos dentro do clone em `ansible/` (onde está o `ansible.cfg`), instale as collections com `ansible-galaxy collection install -r requirements.yml` e, se usou venv, ative-o antes (`source ~/.venvs/ansible/bin/activate`).
- **Ansible não conecta por SSH ou falha no `sudo`:** teste `ssh <usuario>@<IP_DA_LAN>` na controladora, confira `ansible_host`/`ansible_user` em `inventory.yml` e a chave (`ansible_ssh_private_key_file` se não for `~/.ssh/id_ed25519`). Para diagnosticar use `ansible all -i inventory.yml -m ansible.builtin.ping -vvv`; a senha pedida por `--ask-become-pass` é a do `sudo` no notebook.
- **`Permission denied (publickey,password)` no Ansible mesmo entrando com `ssh <usuario>@<IP>` e senha:** o `ssh` interativo pergunta a senha, mas o Ansible não (e sem `sshpass` nem tenta autenticação por senha). Copie sua chave pública para o servidor e aponte-a no inventário:
  ```bash
  ssh-copy-id -i ~/.ssh/id_ed25519.pub <usuario>@<IP_DA_LAN>
  ssh -o BatchMode=yes <usuario>@<IP_DA_LAN> true   # não deve pedir senha
  ```
  Em `inventory.yml`, descomente/ajuste `ansible_ssh_private_key_file` e confirme com `ansible all -m ansible.builtin.ping`.
- **SSH recusado após o playbook:** verifique `homelab_ssh_public_keys` (precisa de uma chave válida) e se o IP de origem está em `homelab_ssh_allowed_cidrs`; rode `sudo ufw status verbose` no servidor.
- **Host key mudou:** `ssh-keygen -R <IP-ou-hostname>` e conecte de novo.
- **Tailscale não conectou:** exporte `TAILSCALE_AUTHKEY` e rode o playbook de novo, ou execute no servidor `sudo tailscale up --hostname=homelab --ssh` e depois reaplique o playbook.
- **Caddy não resolve o hostname `homelab`:** teste `getent hosts homelab` na VPS; se o MagicDNS não estiver disponível ali, use o IP Tailscale do notebook (`tailscale ip -4`) no lugar de `homelab` no Caddyfile.
- **Permissão nos volumes:** confira `id` do usuário no servidor e ajuste `homelab_puid`/`homelab_pgid` em `group_vars/homelab.yml`; rode o playbook novamente. Para o Seerr, o dono de `config/seerr` precisa ser `1000:1000` (o playbook ajusta).
- **Sonarr/Radarr/Lidarr com erro `download client qBittorrent places downloads in /downloads ...`:** a imagem do qBittorrent usa `/downloads` por padrão, mas o compose só monta `./data:/data`; não crie mapeamento remoto. Em **qBittorrent → Ferramentas → Opções → Downloads**, ajuste o caminho padrão para `/data/downloads` (e o de incompletos para `/data/downloads/incomplete`, se ativado). Selecione os torrents existentes e use **Definir local** para movê-los para `/data/downloads`; depois reinicie o Sonarr/Radarr/Lidarr (ou aguarde o próximo health check) para limpar o aviso.
- **Seerr não inicia ou perdeu dados:** confira `sudo docker compose logs seerr`; se houver um diretório `config/jellyseerr`, faça backup antes de rodar o playbook, que o renomeia para `config/seerr`, ajusta o dono para `1000:1000` e deixa a primeira subida importar os dados.
- **Foundry não instala ou não licencia:** confirme que `FOUNDRY_ADMIN_KEY` e `FOUNDRY_LICENSE_KEY` estão definidos, que o arquivo `/srv/homelab/config/foundry/container_cache/foundryvtt-14.371.zip` existe com esse nome exato, que a imagem está em `ghcr.io/felddy/foundryvtt:14.371` e que o `hostname: foundry` do compose não foi alterado; veja `sudo docker compose logs foundry`. Se o zip estiver corrompido ou for da versão errada, baixe novamente a distribuição Node.js 14.371 em foundryvtt.com.
- **Foundry rejeita o WebSocket (`Rejected socket handshake from origin ...`):** confira em `/srv/homelab/config/foundry/Config/options.json` se `hostname` é o domínio público, `proxySSL` é `true` e `proxyPort` é `443` (ou a porta pública do Caddy). O compose não usa `CONTAINER_PRESERVE_CONFIG`, então esse arquivo é regenerado a partir do `.env` a cada start; após alterar `FOUNDRY_HOSTNAME`, `FOUNDRY_PROXY_SSL` ou `FOUNDRY_PROXY_PORT`, rode o playbook ou recrie o container com `sudo docker compose --profile foundry up -d --force-recreate foundry`.
- **Jellyfin sem transcode por hardware:** verifique `/dev/dri` no host e os drivers; a imagem LinuxServer ajusta as permissões automaticamente. Se usar a imagem oficial `jellyfin/jellyfin`, adicione `group_add` com o GID de `render` (`getent group render`) e monte `/dev/dri`.
- **Serviço sob demanda não acorda ou demora:** confira `systemctl status homelab-proxy-<serviço>.socket homelab-proxy-<serviço>.service`, `journalctl -u homelab-proxy-<serviço>.service` e `sudo docker compose logs <serviço>`. O helper aguarda até `homelab_wake_timeout_secs` (120 s; Foundry 300 s) a porta local abrir; se o container não existir, o serviço falha com erro claro no journal.
- **Serviço para sozinho durante uso:** o timeout mede conexões TCP/WebSockets abertas no proxy, não atividade interna do container. Aumente `homelab_idle_timeout`, remova o serviço de `homelab_idle_services` ou, no caso de qBittorrent, mantenha-o fora da lista (padrão). O `ExecStopPost` e o coletor usam `docker stop -t 20`, permitindo shutdown gracioso.
- **Cliente da LAN não acessa um serviço em `http://<homelab_lan_ip>:<porta>`:** confirme que o serviço não está em `homelab_lan_exclude_services`, veja se `sudo ss -ltnp | grep <porta>` mostra `<homelab_lan_ip>:<porta>` e o IP Tailscale, e confira `sudo ufw status` liberando `<porta>/tcp` para `homelab_lan_cidr`. Se o app expirar o timeout no primeiro acesso após ociosidade (ex.: Jellyfin), tente novamente ou remova o serviço de `homelab_idle_services`.
- **Integração interna não acorda o serviço:** se Sonarr/Radarr/Seerr/etc. apontam para `http://sonarr:8989` (nome do container), a conexão vai direto pela rede Docker e não passa pelo socket systemd. Troque por `http://homelab:8989` ou `http://<TS_IP>:8989`.
- **Cloudflare mostra página de erro ao abrir um serviço ocioso:** confirme que o Caddyfile da VPS tem `response_header_timeout 3s` no `reverse_proxy`, o bloco `handle_errors 502 503 504 { import wake_page }` e que `/var/www/wake/index.html` existe e é legível pelo Caddy (no container, o diretório precisa estar montado). Com o serviço parado, `curl -sSI https://seerr.example.com` (use o seu domínio) deve retornar `200`, `Cache-Control: no-store` e `X-Homelab-Waking: 1`; depois que o container sobe, a página recarrega sozinha. Acesso direto pela tailnet ou pela LAN não usa essa página.
- **Porta ocupada ao iniciar socket (`Address already in use`):** provavelmente há container antigo ainda publicado em `${TS_IP}` em vez de `127.0.0.1`; rode `sudo docker compose up -d --remove-orphans` em `/srv/homelab` e verifique com `sudo ss -ltnp | grep <porta>`. Se necessário, pare o container antigo antes de reaplicar o playbook.
- **Sockets `homelab-proxy-*.socket` inativos após reboot:** rode o playbook novamente para atualizar as units e confira com `systemctl status homelab-proxy-<serviço>.socket` e `sudo ss -ltnp | grep <porta>`. O template atual usa `FreeBind=true` e não depende de `After=network.target`/`tailscaled.service`, evitando ciclos de ordenação com `sockets.target`.
- **Túnel SSH com `channel 2: open failed: Connection refused`:** no servidor, `homelab` resolve para `127.0.1.1` via `/etc/hosts`, não para o IP Tailscale. Use `${TS_IP}` no destino do `-L` e confirme que o socket correspondente está ativo.
- **Pi-hole não resolve nos clientes:** o DHCP do Pi-hole fica desligado por padrão; cada cliente precisa apontar manualmente o DNS para `<homelab_lan_ip>`. Confirme que o cliente está usando esse DNS, veja `sudo docker logs pihole`, `sudo docker exec pihole pihole status` e `sudo ss -lntup | grep -E ':(53|67)\b'`. O DNS deve ouvir em `<homelab_lan_ip>:53` (e loopback), não no IP Tailscale, e o UFW deve liberar 53/tcp e 53/udp para a LAN. Se `homelab_pihole_dhcp_enabled=true`, garanta que o DHCP do roteador não está ativo para evitar conflito.
- **UI do Pi-hole inacessível em `http://homelab:8082` ou `http://<homelab_lan_ip>:8082`:** confirme `systemctl status homelab-proxy-pihole.socket` e que `PIHOLE_ADMIN_PASSWORD` foi exportada ao rodar o playbook. A senha fica em `/srv/homelab/.env` (arquivo `0600`); alterá-la exige exportar o novo valor e rodar o playbook novamente.
- **Dashboard LAN não abre em `http://<homelab_lan_ip>:8090`:** confirme `systemctl status homelab-dashboard.service`, `sudo ss -ltnp | grep 8090` (deve mostrar `<homelab_lan_ip>:8090`, não `0.0.0.0` nem o IP Tailscale), `sudo ufw status` e teste `curl -s http://<homelab_lan_ip>:8090/api/status`. Se `homelab_lan_ip` foi alterado, rode o playbook novamente; o serviço só inicia se o IP configurado existir no host.
- **Dashboard mostra cards em `Erro`:** confirme que o Docker está ativo (`systemctl status docker`) e que os containers existem (`sudo docker compose ps` em `/srv/homelab`). O backend consulta `/var/run/docker.sock`; veja `journalctl -u homelab-dashboard.service -f` para detalhes. Se o Docker foi reiniciado, o dashboard se recupera no próximo ciclo de atualização (a cada 5 s com a página aberta).
- **Ação Iniciar/Parar/Reiniciar falha no dashboard:** a mensagem de erro vem da API do Docker (por exemplo, container inexistente ou timeout). Confirme o nome do container em `compose.yml`, o log do serviço e, se necessário, execute a ação manualmente com `sudo docker start|stop|restart <container>`. O dashboard não remove containers nem altera `compose.yml`; para Foundry desativado, a ação é recusada de propósito.
- **Ícones do dashboard aparecem como letras:** o cliente não conseguiu baixar os ícones do CDN (sem internet, bloqueador ou firewall). O painel continua funcional com o fallback de inicial; libere `cdn.jsdelivr.net` (ícones) e `fonts.googleapis.com`/`fonts.gstatic.com` (fonte) no navegador, se quiser os ícones oficiais.

## Referências

- **Ansible:** [ansible.builtin.systemd_service](https://docs.ansible.com/projects/ansible/latest/collections/ansible/builtin/systemd_service_module.html), [ansible.posix.authorized_key](https://docs.ansible.com/projects/ansible/latest/collections/ansible/posix/authorized_key_module.html), [community.general.timezone](https://docs.ansible.com/projects/ansible/latest/collections/community/general/timezone_module.html), [community.general.ufw](https://docs.ansible.com/projects/ansible/latest/collections/community/general/ufw_module.html)
- **systemd:** [systemd.socket](https://www.freedesktop.org/software/systemd/man/latest/systemd.socket.html), [systemd-socket-proxyd](https://www.freedesktop.org/software/systemd/man/latest/systemd-socket-proxyd.html), [systemd.service](https://www.freedesktop.org/software/systemd/man/latest/systemd.service.html), [systemd.timer](https://www.freedesktop.org/software/systemd/man/latest/systemd.timer.html)
- **Docker:** [Install Docker Engine on Ubuntu](https://docs.docker.com/engine/install/ubuntu/), [Docker Compose](https://docs.docker.com/compose/)
- **Tailscale:** [Install on Linux](https://tailscale.com/docs/install/linux), [`tailscale up`](https://tailscale.com/docs/reference/tailscale-cli/up), [Tailscale SSH](https://tailscale.com/kb/1193/tailscale-ssh), [Grants syntax](https://tailscale.com/docs/reference/syntax/grants), [Policy file syntax](https://tailscale.com/docs/reference/syntax/policy-file)
- **LinuxServer.io:** [Jellyfin](https://docs.linuxserver.io/images/docker-jellyfin/), [qBittorrent](https://docs.linuxserver.io/images/docker-qbittorrent/), [Sonarr](https://docs.linuxserver.io/images/docker-sonarr/), [Radarr](https://docs.linuxserver.io/images/docker-radarr/), [Lidarr](https://docs.linuxserver.io/images/docker-lidarr/), [Prowlarr](https://docs.linuxserver.io/images/docker-prowlarr/), [Jackett](https://docs.linuxserver.io/images/docker-jackett/), [Bazarr](https://docs.linuxserver.io/images/docker-bazarr/), [PUID/PGID](https://docs.linuxserver.io/general/understanding-puid-and-pgid/)
- **Seerr:** [Docker](https://docs.seerr.dev/getting-started/docker/), [Reverse proxy](https://docs.seerr.dev/extending-seerr/reverse-proxy/), [Banco de dados](https://docs.seerr.dev/extending-seerr/database-config/), [Backups](https://docs.seerr.dev/using-seerr/backups/)
- **Navidrome:** [Instalação com Docker](https://navidrome.org/docs/installation/docker/), [Opções de configuração](https://navidrome.org/docs/usage/configuration/options/)
- **Pi-hole:** [Docker Pi-hole](https://github.com/pi-hole/docker-pi-hole), [DHCP e modos de rede](https://docs.pi-hole.net/docker/DHCP/), [Configuração](https://docs.pi-hole.net/docker/configuration/), [Referência do FTL](https://docs.pi-hole.net/ftldns/configfile/)
- **Jellyfin:** [Aceleração por hardware Intel](https://jellyfin.org/docs/general/post-install/transcoding/hardware-acceleration/intel), [Instalação em container](https://jellyfin.org/docs/general/installation/container/)
- **Foundry VTT:** [Imagem felddy/foundryvtt-docker](https://github.com/felddy/foundryvtt-docker), [Guia Docker Compose](https://github.com/felddy/foundryvtt-docker/blob/develop/docs/deployment/docker-compose.md), [Proxy reverso com Caddy](https://github.com/felddy/foundryvtt-docker/blob/develop/docs/deployment/reverse-proxy-caddy/README.md)
- **Caddy:** [Diretiva reverse_proxy](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy), [Diretiva handle_errors](https://caddyserver.com/docs/caddyfile/directives/handle_errors), [Diretiva file_server](https://caddyserver.com/docs/caddyfile/directives/file_server)
- **Dashboard:** [homarr-labs/dashboard-icons](https://github.com/homarr-labs/dashboard-icons) (ícones dos serviços via CDN jsDelivr)
