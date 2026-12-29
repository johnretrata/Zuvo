<p align="center"><img src="assets/icone.png" width="128" alt="Zuvo"></p>
<h1 align="center">Zuvo</h1>
<p align="center">Gerenciador de downloads leve para Windows, em português.<br>
Idealizado por <a href="https://github.com/johnretrata"><b>@johnretrata</b></a></p>
<p align="center"><a href="../../releases/latest"><b>⬇ Baixar</b></a></p>
<p align="center"><img src="docs/downloads.png" width="820" alt="Tela de downloads"></p>

## O que faz

- **Fila** com pausar, continuar, prioridade, ordem por arrastar e histórico com busca.
- **Várias conexões por arquivo**, e continua de onde parou quando o site permite.
- **Links de arquivos, vídeos** (YouTube, Instagram, TikTok e outros), **torrents e magnet**.
- **Pastas de nuvem e playlists**: o app mostra o que tem dentro, com as subpastas, e você marca o que quer baixar.
- **Google Drive, OneDrive e Dropbox**: links públicos sem conta. Conectando a sua conta, também links privados, pastas do Drive e os seus arquivos.
- **Limite de velocidade** total e por item, quantidade de downloads ao mesmo tempo, horário permitido e agendamento por item.
- Percebe **links copiados**, aceita links, atalhos, listas `.txt` e `.torrent` arrastados.
- Ícone na bandeja, aviso ao terminar e opção de abrir a pasta no fim.

Limites conhecidos: torrents não obedecem ao limite de velocidade, e não há suporte a sites de hospedagem com captcha.

## Instalar

Em [Releases](../../releases/latest), baixe um dos dois:

- **`...-Instalador.exe`**: instala como qualquer programa.
- **`...-Portatil.zip`**: descompacte em qualquer pasta e abra o `.exe`. Tudo fica dentro da pasta.

Quando for preciso, o app oferece baixar yt-dlp, FFmpeg, Deno, rclone e Gopeed com um clique. Nada disso é instalado no Windows.

O Windows pode mostrar **"O Windows protegeu o computador"**, porque o app ainda não tem assinatura digital paga. Clique em **Mais informações** e em **Executar assim mesmo**.

## Para quem desenvolve

`INICIAR.bat` abre direto do código (na primeira vez prepara um Python próprio na pasta). `GERAR_VERSOES.bat` cria o instalador e o portátil em `versoes/`. Veja [LEIA-ME.md](LEIA-ME.md).

```
pip install -r requirements.txt pytest
pytest testes
```

## Licença

[MIT](LICENSE). Usa [PySide6](https://www.qt.io/qt-for-python) (LGPLv3). Programas separados, baixados dos sites oficiais e não incluídos aqui: [yt-dlp](https://github.com/yt-dlp/yt-dlp) (Unlicense), [FFmpeg](https://ffmpeg.org) (GPL), [Deno](https://deno.com) (MIT), [rclone](https://rclone.org) (MIT) e [Gopeed](https://github.com/GopeedLab/gopeed) (GPL-3.0, sem modificações).
