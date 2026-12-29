# Zuvo: como funciona por dentro

## Abrir e publicar

1. **INICIAR.bat** abre o app direto do código. Na primeira vez prepara tudo, em alguns minutos.
2. **GERAR_VERSOES.bat** cria em `versoes\` o `-Instalador.exe` e o `-Portatil.zip`.
3. Versão nova: mude `APP_VERSAO` em `baixador\__init__.py`, gere os arquivos e crie uma Release com a tag `vX.Y.Z` e os dois arquivos. O app avisa quem já usa. Não mude o final dos nomes dos arquivos nem o `AppId` do instalador.

O nome do app fica em `APP_NOME`, em `baixador\__init__.py`.

Onde ficam os dados: na versão instalada, em `%LOCALAPPDATA%\<nome do app>`; na portátil, na pasta do app.

## Cuidados que não podem se perder

- Contas de nuvem com a menor permissão possível (`SO_LEITURA`, em `core/nuvens.py`). Nada no app escreve ou apaga na nuvem.
- Nenhum programa ou instalador baixado é usado sem conferir o SHA-256. `testes/test_seguranca.py` garante isso.
- Logins nunca vão para o GitHub (`.gitignore`) nem aparecem em mensagens.
- Nada é instalado no Windows, nenhum arquivo existente é sobrescrito, e desinstalar mantém configurações e downloads.
- O app abre sem administrador, e atualizar pode ser desligado.

## Quem baixa o quê

| Tipo | Motor |
|---|---|
| Arquivos, Google Drive, OneDrive, Dropbox | próprio (`core/motor_http.py`) |
| Vídeos | yt-dlp + FFmpeg (+ Deno para o YouTube) |
| Torrent, magnet, ed2k | Gopeed, controlado pela API dele só neste computador |
| Login das nuvens | rclone (a mesma conexão do Google Drive usada pelo EditBox) |

O Gopeed não faz os downloads comuns porque não tem limite de velocidade. O yt-dlp só aceita limite ao abrir: cada vídeo recebe o limite total dividido pela quantidade de downloads ao mesmo tempo.

## Estrutura

```
baixador/
  __init__.py      nome, versão e links
  app.py           janela, bandeja, área de transferência, abertura única
  core/
    fila.py        a fila: o que baixa agora, limites, horários
    motor_http.py  motor_video.py  motor_torrent.py  nuvens.py
    links.py       reconhece o tipo de cada link
    agenda.py  limite.py  banco.py  config.py  ferramentas.py  rede.py
    tema.py  icones.py  marca.py  idioma.py  traducoes.py
  telas/           downloads, historico, nuvens, ajustes, sobre
testes/            pytest (os de vídeo e torrent usam os programas de verdade, se estiverem no PATH)
```

## Idiomas

Português (padrão), inglês e espanhol. A pessoa troca no rodapé do menu lateral, como no EditBox, e o app reabre no idioma escolhido. Se houver algo baixando, a troca fica para a próxima abertura.

Todo texto da tela, inclusive os erros, fica em português dentro de `tr("...")`. Texto novo: acrescente a linha com o inglês e o espanhol em `core/traducoes.py`; `testes/test_idiomas.py` avisa se faltar. Idioma novo: acrescente uma coluna lá e o nome em `IDIOMAS_APP` e `LOCAIS`, em `core/idioma.py`.
