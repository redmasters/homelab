# Homelab

Media server e serviços pessoais rodando em um notebook **Positivo Stilo XC7660** com **Ubuntu Server**, atrás do **Tailscale**. A VPS **Oracle** expõe o necessário via **Caddy** (HTTPS público) e mantém o **Postgres**, também na mesma tailnet.

## Arquitetura

```
Internet
   │
   ▼
Oracle VPS
 ├─ Caddy (HTTPS público, reverse proxy)
 ├─ Postgres
 └─ Tailscale ───────────────┐
                             │ tailnet (WireGuard)
                             ▼
Notebook Ubuntu Server ("homelab")
 ├─ Tailscale NATIVO (systemd, /var/lib/tailscale)
 ├─ systemd sockets em TS_IP (ativação sob demanda)
 └─ Docker Compose (/srv/homelab, UIs em 127.0.0.1)
     ├─ Jellyfin       :8096
     ├─ Seerr          :5055
     ├─ Prowlarr       :9696
     ├─ Sonarr         :8989
     ├─ Radarr         :7878
     ├─ Lidarr         :8686
     ├─ Bazarr         :6767
     ├─ qBittorrent    :8081 (BT :6881)
     ├─ Navidrome      :4533
     └─ Foundry VTT    :30000 (profile "foundry", opcional)
```

- **Tailscale nativo no Ubuntu**, não em container. Isso resolve o problema antigo do ZimaOS: o estado fica persistente em `/var/lib/tailscale/tailscaled.state`, o hostname é fixo (`homelab`), o IP Tailscale não muda a cada boot e o Caddy na Oracle não precisa mais ser editado após reiniciar (`zima` → `zima-1`).
- **Serviços em Docker Compose**: as UIs dos containers ficam publicadas só em `127.0.0.1`; sockets systemd em `${TS_IP}:<porta>` encaminham o tráfego Tailscale para elas. Apenas as portas de torrent do qBittorrent (`6881/tcp` e `6881/udp`) ficam publicadas direto em `${TS_IP}`. Nada do notebook fica exposto à internet.
- **Ativação sob demanda:** serviços ociosos têm o container parado após um período sem conexões e são religados automaticamente na próxima conexão ao socket, economizando RAM e CPU no notebook de 4 GB. Veja [Ativação sob demanda](#ativação-sob-demanda-ociosidade).
- **SSH** fica disponível via OpenSSH (chave pública) e Tailscale SSH (`tailscale up --ssh`) assim que o playbook termina.
- **Oracle** continua com Caddy + Postgres; só o upstream do Caddy muda para o novo IP/nome Tailscale.

### Hardware e limites

- Positivo Stilo XC7660: **Intel i3-6006U**, **4 GB RAM**, **HD 5400 RPM**, GPU **Intel HD 520**.
- 4 GB é apertado para toda a stack: o playbook aplica **zram**, swapfile de 2 GB, `mem_limit` nos containers e log rotation.
- Se possível, faça upgrade para **8–16 GB de RAM** e coloque um **SSD** para SO/configs/DBs, deixando o HD para mídia.
- Jellyfin: use **direct play** (1080p H.264/AAC). O HD 520 (Skylake, 6ª geração) faz QuickSync de H.264 e HEVC 8-bit (não faz HEVC 10-bit), mas a CPU não aguenta transcodificação pesada. O container LinuxServer usa `/dev/dri` e ajusta automaticamente as permissões do usuário interno `abc`; a imagem oficial exigiria `group_add` com o GID do grupo `render` (`getent group render`). O cache/transcodes fica em `cache/jellyfin` (montado em `/config/cache`).
- Notebook como servidor: o playbook ignora a tampa fechada e mascara suspensão/hibernação. A bateria funciona como UPS.

## Estrutura do repositório

```
.
├── README.md
├── ansible/
│   ├── ansible.cfg
│   ├── inventory.example.yml
│   ├── requirements.yml
│   ├── site.yml
│   ├── group_vars/
│   │   └── homelab.yml
│   ├── files/
│   │   ├── compose.yml
│   │   ├── homelab-idle-gc.service
│   │   ├── homelab-idle-gc.timer
│   │   └── homelab-wake.sh
│   └── templates/
│       ├── env.j2
│       ├── docker-daemon.json.j2
│       ├── homelab-idle-gc.j2
│       ├── homelab-proxy.service.j2
│       ├── homelab-proxy.socket.j2
│       ├── zramswap.j2
│       ├── sysctl-homelab.conf.j2
│       ├── logind-homelab.conf.j2
│       └── sshd-homelab.conf.j2
└── docs/
    ├── Caddyfile.example
    └── tailscale-acl.example.hujson
```

## Pré-requisitos

1. **Ubuntu Server** instalado no notebook com o pacote **OpenSSH Server** habilitado (marque na instalação; se não marcou, rode no console local: `sudo apt update && sudo apt install -y openssh-server`). Configure um IP fixo na instalação conforme a seção [IP fixo no instalador do Ubuntu Server](#ip-fixo-no-instalador-do-ubuntu-server).
2. Acesso SSH da máquina controladora ao notebook pela LAN, com um usuário existente que tenha `sudo` (por padrão, `red`).
3. **Ansible** (`ansible-core` 2.14+) **na controladora** (este computador), não no notebook. Exemplo com venv:
   ```bash
   python3 -m venv ~/.venvs/ansible
   source ~/.venvs/ansible/bin/activate
   pip install 'ansible-core>=2.14'
   ansible --version
   ```
   Ative o venv (`source ~/.venvs/ansible/bin/activate`) em cada terminal antes de rodar os comandos `ansible-*`, ou instale via `pipx`/pacote da distribuição.
4. **Auth key do Tailscale** (recomendado):
   - Console do Tailscale → Settings → Keys → Generate auth key.
   - Marque **Reusable** e associe uma tag, ex.: `tag:homelab`.
   - Configure `tagOwners`, `grants` e a regra `ssh` conforme `docs/tailscale-acl.example.hujson`.
5. Domínio/subdomínios na Oracle (para o Caddy) e acesso à VPS.

### IP fixo no instalador do Ubuntu Server

Na tela de rede do instalador (**Network connections**), selecione a interface conectada à sua LAN (ex.: `eno1`, `enp...` ou `eth0`) → **Edit IPv4** → método **Manual** e preencha os campos:

| Campo | O que informar | Exemplo |
|---|---|---|
| **Subnet** | A rede em notação CIDR, com a máscara no final — **não** é o IP do notebook. Redes domésticas normalmente usam `/24` (máscara `255.255.255.0`). | `192.168.0.0/24` |
| **Address** | O IP fixo escolhido para o notebook, dentro dessa rede e fora do intervalo DHCP do roteador (ou reservado no DHCP). Não pode estar em uso por outro aparelho; use o mesmo valor em `ansible_host` no `inventory.yml`. | `192.168.0.50` |
| **Gateway** | O IP do roteador na LAN. | `192.168.0.1` |
| **Name servers** | Servidores DNS separados por vírgula. Pode usar o próprio roteador ou DNS públicos; o Tailscale/MagicDNS será configurado depois pelo playbook. | `1.1.1.1, 8.8.8.8` |
| **Search domains** | Domínio local usado para resolver nomes curtos. Em rede doméstica normalmente deixe **em branco**; se o roteador tiver um domínio local (ex.: `lan` ou `home.arpa`), informe-o. Para vários, separe por vírgula. | *(vazio)* |

Exemplo preenchido para uma rede `192.168.0.0/24` com roteador em `192.168.0.1`:

```text
Subnet:         192.168.0.0/24
Address:        192.168.0.50
Gateway:        192.168.0.1
Name servers:   1.1.1.1, 8.8.8.8
Search domains: (deixe vazio)
```

Ajuste a rede conforme o seu roteador: por exemplo, se o gateway for `192.168.15.1`, use `Subnet: 192.168.15.0/24` e `Address: 192.168.15.50`. Se não souber o gateway/DNS, consulte no roteador ou em outro computador conectado à mesma rede (`ip route` mostra a linha `default via ...`; `resolvectl status` ou `cat /etc/resolv.conf` mostra os DNS). Salve a configuração, confirme a tela de revisão e só depois conclua a instalação. Após instalar, valide no notebook com `ip -4 addr show`, `ip route` e `resolvectl status`.

## Instalação automatizada (Ansible)

### Onde o Ansible roda

O Ansible roda **na máquina controladora** (este computador) e se conecta ao notebook por SSH. **Não é necessário clonar o repositório no `homelab`**: o playbook envia `compose.yml`, templates e scripts para o servidor e cria `/srv/homelab`, `/etc/systemd/system/homelab-proxy-*` e `/usr/local/sbin/homelab-*` por conta própria.

Clonar o repositório no notebook é opcional (por exemplo, para consultar os arquivos localmente), mas não é usado por esse fluxo e não substitui o clone na controladora. O arquivo `inventory.yml` fica somente na controladora e está no `.gitignore`.

### 1. Preparar a controladora

Com o venv do Ansible ativo (se optou por venv), clone o repositório onde preferir e instale as collections. Os exemplos abaixo assumem o clone em `~/homelab`; ajuste os caminhos se escolher outro local:

```bash
git clone <URL-DO-REPOSITORIO> ~/homelab
cd ~/homelab
ansible-galaxy collection install -r ansible/requirements.yml
```

Configure o acesso SSH por chave à controladora antes do primeiro playbook. Se ainda não tiver uma chave `ed25519`:

```bash
# Só gere se ainda não existir ~/.ssh/id_ed25519.pub
ssh-keygen -t ed25519
ssh-copy-id -i ~/.ssh/id_ed25519.pub red@192.168.0.50
ssh red@192.168.0.50 true   # deve entrar sem pedir senha e registrar a host key
```

Troque `red` e `192.168.0.50` pelo usuário e IP do notebook. Se usar outro arquivo de chave, descomente e ajuste `ansible_ssh_private_key_file` no `inventory.yml` e exporte `HOMELAB_SSH_PUBKEY="$(cat ~/.ssh/sua_chave.pub)"` antes de rodar o playbook.

### 2. Configurar o inventário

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
```

`inventory.yml` não é versionado. Se o notebook já estiver acessível pela tailnet, `ansible_host` também pode ser o IP Tailscale (`100.x.y.z`) ou `homelab` (MagicDNS); na primeira execução, use o IP da LAN.

### 3. Ajustar variáveis e chaves

Edite `group_vars/homelab.yml` se precisar mudar usuário, timezone, PUID/PGID, CIDRs de SSH ou a ativação sob demanda. O playbook também instala as chaves declaradas em `homelab_ssh_public_keys`, que por padrão inclui `~/.ssh/id_ed25519.pub` da controladora e `HOMELAB_SSH_PUBKEY`; se você conectou com outra chave, garanta que ela esteja nessa lista ou exporte `HOMELAB_SSH_PUBKEY` (o `sshd` só desativa login por senha quando há pelo menos uma chave instalada).

### 4. Exportar segredos e executar

Na controladora, no mesmo terminal (com o venv ativo, se aplicável), exporte os segredos. Eles ficam só no ambiente de execução e no `/srv/homelab/.env` gerado no servidor, com permissão `0600`:

```bash
export TAILSCALE_AUTHKEY=tskey-auth-xxxxxxxxxxxx

# Opcional, só se for ativar o Foundry agora:
# usuario/senha do foundryvtt.com são necessários para baixar a distribuição;
# a license key é opcional (se omitida, o container usa a licença da conta).
export FOUNDRY_ADMIN_KEY='uma-chave-admin-forte'
export FOUNDRY_USERNAME='seu-usuario-ou-email'
export FOUNDRY_PASSWORD='sua-senha'
export FOUNDRY_LICENSE_KEY='...'       # opcional
```

Do diretório `ansible/` do clone na controladora, rode:

```bash
ansible-playbook site.yml --ask-become-pass
```

O `--ask-become-pass` (ou `-K`) solicita a senha do `sudo` no notebook, usada para executar as tarefas como root; não é a senha do SSH. Se o usuário remoto tiver `sudo` sem senha, a opção pode ser omitida. Para diagnosticar a conexão, use `ansible all -i inventory.yml -m ansible.builtin.ping` ou adicione `-vvv` ao playbook.

Depois da primeira execução, reinicie o notebook (`sudo reboot`) para aplicar a configuração do `systemd-logind` (tampa/suspensão) e o grupo `docker` no login do usuário.

Se o notebook já tiver sido reinstalado com o mesmo IP de outra máquina e der erro de host key:

```bash
ssh-keygen -R 192.168.0.50
```

### Reaplicar alterações

Alterações em `group_vars/`, templates, `compose.yml` ou `site.yml` devem ser feitas no clone da controladora; faça `git pull` se estiver usando um repositório remoto e rode o playbook novamente do diretório `ansible/`:

```bash
cd ~/homelab/ansible
ansible-playbook site.yml --ask-become-pass

# Se estiver ativando o Foundry no rerun (segredos exportados no ambiente)
ansible-playbook site.yml --ask-become-pass -e homelab_foundry_enabled=true
```

O playbook é idempotente. Se o IP do notebook mudar (por exemplo, ao passar a usar a tailnet), atualize `ansible_host` em `inventory.yml`.

### O que o playbook faz

- Instala pacotes base (`openssh-server`, `ufw`, `zram-tools`, `smartmontools`, `unattended-upgrades`, `rsync`, `tzdata`).
- Configura timezone, hostname e `/etc/hosts`.
- Instala **OpenSSH** com chave pública no drop-in `00-homelab.conf` (tem precedência sobre `50-cloud-init.conf`), desativa login root e senha quando há chave instalada, e mantém o serviço habilitado.
- Instala **Tailscale nativo** pelo repositório oficial (chave e lista `.tailscale-keyring.list` do release atual), habilita `tailscaled`, conecta com `tailscale up --hostname=homelab --ssh` e obtém o IP Tailscale.
- Configura **zram**, swapfile de 2 GB, sysctl e atualizações automáticas de segurança.
- Configura o notebook para não suspender com a tampa fechada; habilita `smartd`.
- Instala **Docker** pelo repositório oficial no formato DEB822 (`/etc/apt/sources.list.d/docker.sources`), incluindo `docker-buildx-plugin`, log rotation e `live-restore`, e adiciona o usuário ao grupo `docker`.
- Cria `/srv/homelab/{config,cache,data}` com os diretórios de todos os serviços; se existir `config/jellyseerr`, renomeia automaticamente para `config/seerr` e ajusta o dono para UID/GID `1000` (usuário `node` da imagem oficial do Seerr).
- Gera `/srv/homelab/.env` com `TS_IP`, PUID/PGID, timezone e segredos do Foundry.
- Sobe a stack com `docker compose up -d --remove-orphans` (com `--profile foundry` quando `homelab_foundry_enabled=true`).
- Instala o helper `/usr/local/sbin/homelab-wake`, o coletor `/usr/local/sbin/homelab-idle-gc` e as unidades `homelab-proxy-<serviço>.socket`/`.service` (via `systemd-socket-proxyd`), habilitando os sockets em `${TS_IP}:<porta>`; o timer `homelab-idle-gc.timer` roda a cada 5 minutos.
- Para os containers em `homelab_idle_services` após `homelab_idle_timeout` sem conexões e os religa na conexão seguinte; containers ociosos já existentes são parados ao final do deploy.
- Habilita **UFW** negando entrada por padrão, liberando SSH na LAN (RFC1918) e na interface `tailscale0`.

## SSH após a instalação

Com o playbook concluído, o servidor é acessível por SSH:

```bash
# Pela LAN
ssh red@192.168.0.50

# Pela tailnet (IP Tailscale ou MagicDNS)
ssh red@100.x.y.z
ssh red@homelab

# Tailscale SSH (requer regra "ssh" na policy; veja docs/tailscale-acl.example.hujson)
tailscale ssh red@homelab
```

Exemplo de `~/.ssh/config` na controladora:

```sshconfig
Host homelab
    HostName homelab          # ou o IP 100.x.y.z
    User red
    # IdentityFile ~/.ssh/id_ed25519
```

Se quiser restringir o SSH nativo somente à tailnet, remova as faixas RFC1918 de `homelab_ssh_allowed_cidrs` em `group_vars/homelab.yml` depois de validar o acesso via Tailscale. A UFW sempre libera SSH na LAN para não cortar a conexão do Ansible durante a primeira execução.

## Serviços e portas

As UIs são expostas **somente no IP Tailscale** (`TS_IP`, salvo em `/srv/homelab/.env`): o Ansible cria sockets systemd em `${TS_IP}:<porta>` que encaminham para os containers publicados em `127.0.0.1` (a exceção são as portas de torrent do qBittorrent, publicadas direto em `${TS_IP}`). Use `http://homelab:PORTA` com MagicDNS ou `http://100.x.y.z:PORTA`.

| Serviço | Porta | URL via tailnet | Desliga ocioso? | Observações |
|---|---:|---|---|---|
| Jellyfin | 8096 | `http://homelab:8096` | sim | bibliotecas em `/data/media/movies` e `/data/media/tv`; cache em `cache/jellyfin` |
| Seerr | 5055 | `http://homelab:5055` | sim | pedidos de mídia; SQLite local em `config/seerr` (antes Jellyseerr) |
| Prowlarr | 9696 | `http://homelab:9696` | sim* | indexadores |
| Sonarr | 8989 | `http://homelab:8989` | sim* | séries; root folder `/data/media/tv` |
| Radarr | 7878 | `http://homelab:7878` | sim* | filmes; root folder `/data/media/movies` |
| Lidarr | 8686 | `http://homelab:8686` | sim* | música; root folder `/data/media/music` |
| Bazarr | 6767 | `http://homelab:6767` | sim* | legendas |
| qBittorrent | 8081 | `http://homelab:8081` | não (padrão) | WebUI 8081 proxied, BT 6881 TCP/UDP direto em `TS_IP` (`TORRENTING_PORT`), downloads em `/data/downloads` |
| Navidrome | 4533 | `http://homelab:4533` | sim | imagem `navidrome/navidrome`; música em `/data/media/music` (somente leitura) |
| Foundry VTT | 30000 | `http://homelab:30000` | sim (se habilitado) | profile `foundry`; ver abaixo |

`*` Os `*arr` pausam tarefas de fundo enquanto ociosos; veja a seção seguinte para ajustar a lista.

### Diretórios e hardlinks

```
/srv/homelab/
├── compose.yml
├── .env                    # 0600; TS_IP, PUID/PGID, timezone, Foundry
├── config/<serviço>/       # configs e bancos SQLite (seerr/, jellyfin/, foundry/, ...)
├── cache/jellyfin/         # cache/transcodes do Jellyfin (montado em /config/cache)
└── data/
    ├── downloads/          # qBittorrent salva aqui
    └── media/
        ├── movies/
        ├── tv/
        └── music/
```

Os containers do `*arr` e o qBittorrent montam o mesmo diretório host `./data` como `/data`, então imports viram **hardlinks** instantâneos (importante em HD lento e disco de 500 GB). Configure:

- qBittorrent: caminho padrão `/data/downloads`.
- Sonarr: root folder `/data/media/tv`.
- Radarr: root folder `/data/media/movies`.
- Lidarr: root folder `/data/media/music`.
- Jellyfin: bibliotecas em `/data/media/movies`, `/data/media/tv`; o cache (incluindo transcodes) fica em `/config/cache`, persistido no host em `cache/jellyfin`.
- Navidrome: já lê `/music` (mesmo `data/media/music`, somente leitura); usa `user: "${PUID}:${PGID}"` porque a imagem oficial ignora `PUID`/`PGID`.
- qBittorrent: a senha temporária do usuário `admin` aparece nos logs do container na primeira inicialização (`sudo docker compose logs qbittorrent`); troque-a na WebUI.

### Ativação sob demanda (ociosidade)

Cada UI tem um socket systemd (`homelab-proxy-<serviço>.socket`) escutando em `${TS_IP}:<porta>` e um serviço `homelab-proxy-<serviço>.service` que executa `systemd-socket-proxyd` para `127.0.0.1:<porta>`. Na primeira conexão, o systemd chama `/usr/local/sbin/homelab-wake`, que inicia o container e espera a porta local responder; a conexão fica enfileirada no socket até o backend subir. Sem conexões por `homelab_idle_timeout` (padrão `30min`), o proxy encerra; para serviços em `homelab_idle_services`, o `ExecStopPost` para o container. A próxima conexão ao mesmo endereço o inicia de novo — o primeiro acesso após ociosidade pode levar alguns segundos.

Padrões em `ansible/group_vars/homelab.yml`:

```yaml
homelab_idle_stop_enabled: true
homelab_idle_timeout: 30min
homelab_idle_services:
  - jellyfin
  - seerr
  - prowlarr
  - sonarr
  - radarr
  - lidarr
  - bazarr
  - navidrome
  - foundry
```

- O **qBittorrent** fica fora por padrão: downloads/seeds ativos não aparecem como conexões na WebUI e seriam interrompidos. Se colocar `qbittorrent` na lista, aceite que torrents ativos param após o timeout.
- Os **`*arr`** pausam tarefas de fundo (RSS, importação, monitoramento, sincronização) enquanto ociosos. Para automação 24/7, remova os serviços desejados de `homelab_idle_services` e rode o playbook novamente.
- Conexões ativas contam como uso: streaming do Jellyfin, sessões/WebSockets do Foundry e conexões abertas de clientes mantêm o serviço ligado; o timeout só dispara depois que todas fecham.
- Configure integrações entre serviços pelo endereço da tailnet (`http://homelab:<porta>` ou `http://<TS_IP>:<porta>`), não pelo nome interno do container Docker; chamadas diretas entre containers ignoram o socket systemd e não acordam o serviço.
- O Foundry só ganha socket/unidades quando `homelab_foundry_enabled=true`; ao desativar o profile, as unidades são removidas no playbook. No primeiro start ele pode baixar a distribuição; por isso o timeout de espera dele é maior (`homelab_wake_timeout_overrides.foundry: 300` segundos), e o arquivo fica em cache no volume `/data/container_cache` para os próximos starts.
- O timer `homelab-idle-gc.timer` roda `homelab-idle-gc` a cada 5 minutos e para containers de serviços em `homelab_idle_services` cujo proxy systemd esteja inativo (por exemplo, após reboot ou atualização do Docker em que o container subiu sozinho). Se o proxy estiver ativo/ativando, o container é preservado.
- Para desligar essa economia e manter tudo sempre ligado, use `homelab_idle_stop_enabled: false` e rode o playbook novamente; os sockets de proxy continuam existindo, mas os containers não são mais parados automaticamente.

**Alternativas consideradas:** um timer fixo com `docker stop/start` é simples, porém não religa sob demanda e pode interromper uso em andamento; `docker pause` não libera a RAM do processo; scripts que inspecionam conexões com `ss` ou APIs são frágeis e têm corrida entre checar e parar. A ativação por socket do systemd usa o próprio kernel/systemd para enfileirar a conexão, é transparente para o cliente e mantém as portas fora do `TS_IP` fechadas.

### Seerr (migração do Jellyseerr)

O Jellyseerr foi substituído pelo **Seerr** (`ghcr.io/seerr-team/seerr`). O compose já usa o novo serviço/container `seerr`, com `init: true`, healthcheck e `config/seerr`. A primeira inicialização com o código do Seerr migra automaticamente os dados do Jellyseerr/Overseerr (sem passos manuais), desde que o diretório de configuração seja preservado. Faça backup de `config/jellyseerr` antes de atualizar; o playbook renomeia `config/jellyseerr` → `config/seerr` e ajusta o dono para `1000:1000` (usuário `node` da imagem). A porta continua `5055`. Se usar banco externo, o Seerr também aceita PostgreSQL via variáveis `DB_TYPE=postgres`/`DB_*`, mas o padrão deste homelab é SQLite local.

### Ativar o Foundry VTT

O Foundry exige licença e consome cerca de 1 GB de RAM, por isso fica no profile `foundry` e desativado por padrão. A imagem usada é `ghcr.io/felddy/foundryvtt:14` (tag de versão maior recomendada pela documentação; `:release`/`:latest` acompanham a versão estável atual). Na controladora, com o venv ativo e dentro de `ansible/`, ative com:

```bash
cd ~/homelab/ansible
export FOUNDRY_ADMIN_KEY='sua-chave-admin'
export FOUNDRY_USERNAME='seu-usuario-ou-email'
export FOUNDRY_PASSWORD='sua-senha'
export FOUNDRY_LICENSE_KEY='sua-licenca'     # opcional
# Opcional, para acessar via Caddy com HTTPS em foundry.redmaster.tech:
export FOUNDRY_HOSTNAME=foundry.redmaster.tech
export FOUNDRY_PROXY_SSL=true
ansible-playbook site.yml --ask-become-pass -e homelab_foundry_enabled=true
```

Usuário/senha do foundryvtt.com são necessários para baixar a distribuição; a license key é opcional. O container exige `hostname` fixo (`foundry`) porque a licença é vinculada a ele, e o compose mantém `CONTAINER_PRESERVE_CONFIG=true`. O playbook só cria o socket `homelab-proxy-foundry.socket` em `TS_IP:30000` quando `homelab_foundry_enabled=true`; por isso, se preferir editar os segredos manualmente em `/srv/homelab/.env`, rode o playbook com essa variável em vez de apenas `docker compose --profile foundry up -d` (sem o socket, o container fica em `127.0.0.1:30000` e inacessível pela tailnet). As variáveis `FOUNDRY_HOSTNAME` e `FOUNDRY_PROXY_SSL` são gravadas no `.env` e repassadas ao container pelo compose.

Acesse `http://homelab:30000` pela tailnet ou `https://foundry.redmaster.tech` via Caddy. Em máquinas com 4 GB, o Foundry é incluído em `homelab_idle_services` e para quando fica ocioso. Expor o Foundry publicamente é menos seguro; se não precisar, remova o bloco `foundry.redmaster.tech` do Caddyfile.

## Caddy na Oracle

O `docs/Caddyfile.example` parte do Caddyfile atual da Oracle (`redmaster.tech`) e aponta os serviços que já foram para o novo notebook para o hostname Tailscale `homelab`. Resumo das mudanças em relação ao arquivo antigo com `zimaos`:

| Site | Antes | Agora |
|---|---|---|
| `redmaster.tech` | GitHub Pages | inalterado |
| `homelab.redmaster.tech` | dashboard + `/jellyfin*` → `zimaos:8097` | dashboard + `/jellyfin*` → `homelab:8096` |
| `jellyseer.redmaster.tech` | `zimaos:5055` | `homelab:5055` (Seerr; hostname antigo mantido) |
| `navidrome.redmaster.tech` | `zimaos:4533` | `homelab:4533` |
| `foundry.redmaster.tech` | `zimaos:30000` | `homelab:30000` + `FOUNDRY_HOSTNAME`/`FOUNDRY_PROXY_SSL` no notebook |
| `financesk`, `kavita`, `barber`, `zimaos` | `zimaos:*` | fora do compose deste repo; mantidos como estavam até migrar |

- `homelab` é o MagicDNS do notebook. Se o Caddy na Oracle não resolver MagicDNS, troque `homelab` por `100.x.y.z` (o `TS_IP` em `/srv/homelab/.env` ou `tailscale ip -4` no notebook). Teste no host do Caddy com `getent hosts homelab`.
- As portas `8096`, `5055`, `4533` e `30000` têm sockets systemd no notebook: o primeiro acesso após ociosidade acorda o container (pode levar alguns segundos; o Caddy mantém a conexão).
- O Jellyfin por subcaminho (`/jellyfin*`) pode não carregar os assets sem configurar o Base URL do Jellyfin. Se ocorrer, crie `jellyfin.redmaster.tech` apontando para `homelab:8096` e ajuste o link no dashboard.
- Para o Foundry em HTTPS, exporte `FOUNDRY_HOSTNAME=foundry.redmaster.tech` e `FOUNDRY_PROXY_SSL=true` antes de rodar o playbook (o `.env` e o compose já repassam as variáveis) e recrie o container.
- `jellyseer.redmaster.tech` foi mantido para não quebrar links existentes; se quiser padronizar `seerr.redmaster.tech`, crie o registro DNS e troque o bloco no Caddyfile.
- O `handle_errors` do `homelab.redmaster.tech` agora preserva o status HTTP real (`respond "{http.error.status_code} - Algo deu errado"`); antes o status fixo `500` transformava qualquer erro, inclusive 404, em 500.
- O Caddyfile usa `acme_dns cloudflare`; a instância Oracle precisa do Caddy com o módulo DNS da Cloudflare e de `CLOUDFLARE_API_TOKEN` no ambiente do serviço.
- **Não exponha publicamente** os painéis do `*arr`, qBittorrent ou Prowlarr; acesse-os somente pela tailnet. O `foundry` e o `homelab` estão públicos no Caddyfile atual; se não precisar, remova esses blocos e use `http://homelab:<porta>` pela tailnet.
- Se o Caddy na Oracle roda em container, ele precisa alcançar a tailnet (o mais simples é `network_mode: host`) ou use o MagicDNS com resolução funcionando.
- Valide e recarregue após editar (`caddy validate --config /etc/caddy/Caddyfile` e `sudo systemctl reload caddy`, ou equivalente do seu container).
- ACL de exemplo em `docs/tailscale-acl.example.hujson` (sintaxe atual de `grants` + regra `ssh`): Oracle (`tag:oracle`) só acessa as portas necessárias do notebook (`tag:homelab`), e membros da tailnet acessam UI/serviços.

## Operação

No notebook (via SSH, por exemplo `ssh homelab`):

```bash
# Ver containers e logs
cd /srv/homelab
sudo docker compose ps
sudo docker compose logs -f jellyfin
sudo docker compose logs qbittorrent   # senha temporária inicial do admin

# Atualizar imagens (inclua --profile foundry se usar o Foundry)
sudo docker compose pull && sudo docker compose up -d --remove-orphans
sudo docker compose --profile foundry pull && sudo docker compose --profile foundry up -d --remove-orphans

# Diagnóstico da ativação sob demanda
systemctl list-units 'homelab-proxy-*' --all
systemctl status homelab-proxy-jellyfin.socket
journalctl -u homelab-proxy-jellyfin.service -f
systemctl list-timers homelab-idle-gc.timer
sudo systemctl start homelab-idle-gc.service   # forçar coleta de ociosos agora
```

Na controladora (clone do repositório), para reaplicar o playbook:

```bash
cd ~/homelab/ansible
ansible-playbook site.yml --ask-become-pass

# Se estiver ativando o Foundry no rerun (segredos exportados no ambiente)
ansible-playbook site.yml --ask-become-pass -e homelab_foundry_enabled=true
```

- `sudo docker compose ps` pode mostrar containers `Exited` para serviços ociosos: é o comportamento esperado. Acessar a URL correspondente religa o container pelo socket.
- Depois de `docker compose pull && docker compose up -d`, os containers (inclusive os sob demanda) sobem para atualizar. Rode `sudo systemctl start homelab-idle-gc.service` ou aguarde o timer para pará-los novamente se não estiver usando.
- Para forçar um container específico a ficar parado até a próxima requisição, use `sudo docker stop <container>` (o socket continua escutando e o próximo acesso o inicia de novo).

### Backup sugerido

Use `restic` para enviar para a Oracle (ou outro destino) via Tailscale, com timer systemd:

```bash
# Seerr mantém SQLite; pare-o antes de copiar (ou use snapshot/sqlite3 .backup)
cd /srv/homelab
sudo docker compose stop seerr
restic -r sftp:oracle:/srv/backups/homelab backup \
  /srv/homelab/compose.yml /srv/homelab/.env /srv/homelab/config
sudo docker compose start seerr
```

Não é necessário fazer backup de `/srv/homelab/cache` (transcodes/cache do Jellyfin) nem de `/srv/homelab/data` (mídia); se quiser incluir mídia, use outro destino/estratégia. Para configs com SQLite (`*arr`, Bazarr, Navidrome), pare os containers ou use snapshot/backup consistente do SQLite antes de copiar. Mídia normalmente não precisa de backup — mantenha uma lista dos arquivos ou uma segunda cópia se houver espaço.

### Migrar dados do HD antigo do ZimaOS

Se o HD antigo ainda for legível:

1. Conecte via adaptador USB/SATA e monte **somente leitura**.
2. Copie mídia para `/srv/homelab/data/media/{movies,tv,music}` e configs antigas para `/srv/homelab/config/` (normalmente em `/DATA/AppData` e `/DATA/Media` no ZimaOS).
3. Ajuste dono/permissões: `sudo chown -R 1000:1000 /srv/homelab`.
4. Se o disco estiver com defeito físico, faça imagem com `ddrescue` antes de tentar copiar.

### Upgrade recomendado

- RAM: SODIMM DDR4 compatível (confirme o limite da placa; 8–16 GB fazem muita diferença).
- SSD SATA/M.2 (se houver slot) para SO, Docker, configs e SQLite; mantenha o HD de 500 GB para mídia.

## Docker vs instalação nativa (resumo)

| Critério | Docker Compose | Nativo (apt/systemd) |
|---|---|---|
| Reprodutibilidade | Alta (`compose.yml` + volumes) | Baixa (dependências e passos manuais) |
| Atualização/rollback | Fácil (`pull`/tag) | Trabalhoso |
| Dependências | Isoladas | `*arr` exige .NET; Jellyfin exige repo/ffmpeg |
| Overhead | Pequeno em Linux; controlável com `mem_limit` | Um pouco menor, mas não resolve 4 GB |
| Hardware transcode | `/dev/dri` (LinuxServer ajusta permissões; imagem oficial exige `group_add` com GID de `render`) | Acesso direto, configuração mais simples |
| Rede/Firewall | Portas podem ignorar UFW; por isso bind só no `TS_IP` | UFW direto |
| Tailscale | Problemático em container (estado/TUN) | **Ideal:** systemd + estado persistente |
| Backup/migração | Configs + compose = portátil | Mapear arquivos manualmente |

**Escolha deste repo:** Tailscale **nativo**; todo o resto em **Docker Compose**; Caddy/Postgres mantidos na Oracle.

## Referências

Documentação oficial consultada:

- **Ansible:** [ansible.builtin.systemd_service](https://docs.ansible.com/projects/ansible/latest/collections/ansible/builtin/systemd_service_module.html), [ansible.posix.authorized_key](https://docs.ansible.com/projects/ansible/latest/collections/ansible/posix/authorized_key_module.html), [community.general.timezone](https://docs.ansible.com/projects/ansible/latest/collections/community/general/timezone_module.html), [community.general.ufw](https://docs.ansible.com/projects/ansible/latest/collections/community/general/ufw_module.html)
- **systemd:** [systemd.socket](https://www.freedesktop.org/software/systemd/man/latest/systemd.socket.html), [systemd-socket-proxyd](https://www.freedesktop.org/software/systemd/man/latest/systemd-socket-proxyd.html), [systemd.service](https://www.freedesktop.org/software/systemd/man/latest/systemd.service.html), [systemd.timer](https://www.freedesktop.org/software/systemd/man/latest/systemd.timer.html)
- **Docker:** [Install Docker Engine on Ubuntu](https://docs.docker.com/engine/install/ubuntu/), [Docker Compose](https://docs.docker.com/compose/)
- **Tailscale:** [Install on Linux](https://tailscale.com/docs/install/linux), [`tailscale up`](https://tailscale.com/docs/reference/tailscale-cli/up), [Tailscale SSH](https://tailscale.com/kb/1193/tailscale-ssh), [Grants syntax](https://tailscale.com/docs/reference/syntax/grants), [Policy file syntax](https://tailscale.com/docs/reference/syntax/policy-file)
- **LinuxServer.io:** [Jellyfin](https://docs.linuxserver.io/images/docker-jellyfin/), [qBittorrent](https://docs.linuxserver.io/images/docker-qbittorrent/), [Sonarr](https://docs.linuxserver.io/images/docker-sonarr/), [Radarr](https://docs.linuxserver.io/images/docker-radarr/), [Lidarr](https://docs.linuxserver.io/images/docker-lidarr/), [Prowlarr](https://docs.linuxserver.io/images/docker-prowlarr/), [Bazarr](https://docs.linuxserver.io/images/docker-bazarr/), [PUID/PGID](https://docs.linuxserver.io/general/understanding-puid-and-pgid/)
- **Seerr:** [Docker](https://docs.seerr.dev/getting-started/docker/), [Migração Jellyseerr/Overseerr](https://docs.seerr.dev/migration-guide/), [Reverse proxy](https://docs.seerr.dev/extending-seerr/reverse-proxy/), [Banco de dados](https://docs.seerr.dev/extending-seerr/database-config/), [Backups](https://docs.seerr.dev/using-seerr/backups/)
- **Navidrome:** [Instalação com Docker](https://navidrome.org/docs/installation/docker/), [Opções de configuração](https://navidrome.org/docs/usage/configuration/options/)
- **Jellyfin:** [Aceleração por hardware Intel](https://jellyfin.org/docs/general/post-install/transcoding/hardware-acceleration/intel), [Instalação em container](https://jellyfin.org/docs/general/installation/container/)
- **Foundry VTT:** [Imagem felddy/foundryvtt-docker](https://github.com/felddy/foundryvtt-docker), [Guia Docker Compose](https://github.com/felddy/foundryvtt-docker/blob/develop/docs/deployment/docker-compose.md), [Proxy reverso com Caddy](https://github.com/felddy/foundryvtt-docker/blob/develop/docs/deployment/reverse-proxy-caddy/README.md)
- **Caddy:** [Diretiva reverse_proxy](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy)

Contexto/outros links:

- Caddy + Tailscale: <https://tailscale.com/blog/last-reverse-proxy-you-need>
- Expondo servidor via Oracle + Tailscale: <https://codango.com/the-invisible-tunnel-host-from-your-laptop-via-oracle-cloud-and-tailscale/>
- Vídeo relacionado: <https://www.youtube.com/watch?v=8iRgvhRpyK4&t=395s>
- Site/domínio: <https://controlpanel.tech>
- YAMS (alternativa opinativa): <https://yams.media/install/steps/>
- Legendas: <https://www.opensubtitles.com>, <https://www.legendas.net/>
- Indexador Usenet: <https://nzbgeek.info>

## Troubleshooting

- **Ansible não encontra `inventory.yml`, módulos `community.general` ou comandos `ansible-*`:** rode os comandos dentro do clone em `ansible/` (onde está o `ansible.cfg`), instale as collections com `ansible-galaxy collection install -r requirements.yml` e, se usou venv, ative-o antes (`source ~/.venvs/ansible/bin/activate`).
- **Ansible não conecta por SSH ou falha no `sudo`:** teste `ssh red@<IP>` na controladora, confira `ansible_host`/`ansible_user` em `inventory.yml` e a chave (`ansible_ssh_private_key_file` se não for `~/.ssh/id_ed25519`). Para diagnosticar use `ansible all -i inventory.yml -m ansible.builtin.ping -vvv`; a senha pedida por `--ask-become-pass` é a do `sudo` no notebook.
- **SSH recusado após o playbook:** verifique `homelab_ssh_public_keys` (precisa de uma chave válida) e se o IP de origem está em `homelab_ssh_allowed_cidrs`; `sudo ufw status verbose` no servidor.
- **Host key mudou:** `ssh-keygen -R <IP-ou-hostname>` e conecte de novo.
- **Tailscale não conectou:** exporte `TAILSCALE_AUTHKEY` e rode o playbook de novo, ou execute no servidor `sudo tailscale up --hostname=homelab --ssh` e depois reaplique o playbook.
- **Perdeu o nome antigo no Caddy:** não deve mais acontecer com Tailscale nativo; use o IP Tailscale (`tailscale ip -4`) no `Caddyfile`.
- **Permissão nos volumes:** confira `id` do usuário e ajuste `homelab_puid`/`homelab_pgid` em `group_vars/homelab.yml`; rode o playbook novamente. Para o Seerr, o dono de `config/seerr` precisa ser `1000:1000` (o playbook ajusta).
- **Seerr não inicia ou perdeu dados após migrar do Jellyseerr:** faça backup de `config/jellyseerr` antes; o playbook renomeia para `config/seerr`, ajusta o dono para `1000:1000` e a primeira subida migra o banco automaticamente. Verifique `sudo docker compose logs seerr`.
- **Foundry não baixa/licencia:** confirme `FOUNDRY_USERNAME`/`FOUNDRY_PASSWORD`, `FOUNDRY_ADMIN_KEY` e que o `hostname: foundry` do compose não foi alterado; veja `sudo docker compose logs foundry`.
- **Jellyfin sem transcode por hardware:** verifique `/dev/dri` no host e os drivers; a imagem LinuxServer ajusta as permissões automaticamente. Se usar a imagem oficial `jellyfin/jellyfin`, adicione `group_add` com o GID de `render` (`getent group render`) e monte `/dev/dri`.
- **Serviço sob demanda não acorda ou demora:** confira `systemctl status homelab-proxy-<serviço>.socket homelab-proxy-<serviço>.service`, `journalctl -u homelab-proxy-<serviço>.service` e `sudo docker compose logs <serviço>`. O helper aguarda até `homelab_wake_timeout_secs` (120 s; Foundry 300 s) a porta local abrir; se o container não existir, o serviço falha com erro claro no journal.
- **Serviço para sozinho durante uso:** o timeout mede conexões TCP/WebSockets abertas no proxy, não atividade interna do container. Aumente `homelab_idle_timeout`, remova o serviço de `homelab_idle_services` ou, no caso de qBittorrent, mantenha-o fora da lista (padrão). O `ExecStopPost` e o coletor usam `docker stop -t 20`, permitindo shutdown gracioso.
- **Integração interna não acorda o serviço:** se Sonarr/Radarr/Seerr/etc. apontam para `http://sonarr:8989` (nome do container), a conexão vai direto pela rede Docker e não passa pelo socket systemd. Troque por `http://homelab:8989` ou `http://<TS_IP>:8989`.
- **Porta ocupada ao iniciar socket (`Address already in use`):** provavelmente há container antigo ainda publicado em `${TS_IP}` em vez de `127.0.0.1`; rode `sudo docker compose up -d --remove-orphans` em `/srv/homelab` e verifique com `sudo ss -ltnp | grep <porta>`. Se necessário, pare o container antigo antes de reaplicar o playbook.
