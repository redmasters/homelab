# Homelab Journey

## Media Server

## Sites

YAMS (Yet Another Media Server) is an opinionated media server that just works. No fuss, no complexity - just a smooth, automated media experience that you can set up in minutes!

<https://yams.media/install/steps/>

## Enderecos Locais

qbittorrent: <http://localhost:8081/>

SABnzbd: <http://localhost:8080/>

Radarr: <http://localhost:7878/>

Sonarr: <http://localhost:8989/>

Prowlarr: <http://localhost:9696/>

Bazarr: <http://localhost:6767/>

Jellyfin: <http://localhost:8096/>

Observações:

Voce pode pular a config do SABnzbd, caso nao possua acesso a uma conta usenet paga. O YAMS ira usar apenas o qBittorrent para downloads via torrent.

## Sites utilizados
<www.opensubtitles.com>
<www.legendas.net/>
nzbgeek.info


### Expondo o server
https://codango.com/the-invisible-tunnel-host-from-your-laptop-via-oracle-cloud-and-tailscale/#branding
https://www.youtube.com/watch?v=8iRgvhRpyK4&t=395s
https://controlpanel.tech -- control panel for domain name
https://tailscale.com/blog/last-reverse-proxy-you-need

### Troubleshoots
Geralmente preciso reiniciar o servidor manualmente. O que acaba prejudicando a instancia docker do tailscale e ele n consegue mais conectar no ip anterior por que por algum motivo o sistema o deleta. A solucao por enquanto eh deletar a pasta do tailscale em /AppData e reinstalar.
Entao reconecta via pagina do tailscale, porem isso cria outra conexao com a maquina local (zimaos, zimaos1). Entao tenho que mudar no Caddyfile onde antes era o nome da maquina antiga (ex zima para zima-1) no server oracle para ele redirecionar para a nova maquina. 
