# Dawvas

Uma DAW (programa de gravar e mixar música) simples, feita do zero em Python, pensada para rodar
liso num notebook comum (i5, 16 GB, sem placa de vídeo). O visual é tosco de propósito, como se
tivesse sido desenhado no Paint: a CPU fica para o áudio, não para a interface.

Feita para quem grava voz e violão no celular ou num microfone simples e quer limpar, afinar,
pôr efeitos, uma bateria que acompanha, e tirar um arquivo final, sem aprender um programa enorme.

![Dawvas: violão, voz e a bateria criada a partir do violão; embaixo, os pedais do violão](docs/img/dawvas.png)

**Sumário:** [Baixar](#baixar) · [Primeiros passos](#primeiros-passos-5-minutos) ·
[Faixas e clips](#faixas-e-clips) · [Tocar, loop e metrônomo](#tocar-loop-metrônomo-e-marcadores) ·
[Pedais](#pedais-de-efeito) · [Limpeza](#limpeza-de-voz-e-de-violão) ·
[Afinador](#afinador-de-voz) · [Separar voz](#separar-voz-e-instrumento) ·
[Bateria](#criar-bateria-a-partir-do-violão) · [Salvar e exportar](#salvar-e-exportar) ·
[Atalhos](#atalhos) · [Problemas comuns](#problemas-comuns) ·
[Para desenvolvedores](#para-desenvolvedores)

---

## Baixar

**Não sabe o que é Python? Não precisa.** Baixe o arquivo do seu sistema na página
[**Releases**](https://github.com/pedrodatasci/Dawvas/releases/latest) e abra. Nada mais para
instalar. Para Windows, há também uma página com o passo a passo:
**https://pedrodatasci.github.io/Dawvas/**

| Sistema | Arquivo | Como usar |
|---|---|---|
| **Windows 10/11, sem instalar** | `Dawvas-windows-portatil.zip` | Botão direito no zip → **Extrair tudo...** → abra a pasta `Dawvas` → dois cliques em `Dawvas.exe` |
| Windows 10/11, instalado | `Dawvas-1.1.0-windows-setup.exe` | Abra e siga o assistente. Não pede senha de administrador; cria o atalho no menu Iniciar e faz os projetos `.dawvas` abrirem com dois cliques |
| macOS (Mac M1 ou mais novo) | `Dawvas-1.1.0-macos.dmg` | Abra e arraste o Dawvas para Aplicativos. Na primeira vez: botão direito no app → **Abrir** |
| Linux (Ubuntu 22.04+, Debian 12+, Mint 21+) | `dawvas_1.1.0_amd64.deb` | `sudo apt install ./dawvas_1.1.0_amd64.deb`. Aparece no menu de aplicativos |
| Linux (qualquer distro 64 bits de 2022 para cá) | `Dawvas-1.1.0-x86_64.AppImage` | Não instala nada: `chmod +x` e dois cliques |

> **"O Windows protegeu o computador"?** Aparece porque o Dawvas não tem uma assinatura digital
> paga. Clique em **Mais informações → Executar assim mesmo**. No Mac, o equivalente é o
> botão direito → Abrir.

## Primeiros passos (5 minutos)

1. **Traga o áudio**: arraste um ou mais arquivos da pasta para a janela, ou `Ctrl+I`. Serve quase
   tudo: wav, mp3, flac, ogg, m4a (gravação do celular), aac, opus, wma e até o áudio de vídeos
   (mp4, mov, mkv, webm). Cada arquivo vira uma faixa.
2. **Toque**: `Espaço` toca e para. Clique na régua (em cima) para pular para um ponto.
3. **Corte o que sobra**: ponha o playhead (a linha vermelha) no lugar, `Ctrl+E` corta, clique no
   pedaço e `Delete` apaga.
4. **Ponha efeitos**: clique no nome da faixa e, embaixo, em **+ pedal**. Gire os knobs arrastando
   para cima e para baixo.
5. **Exporte**: `Ctrl+R` e escolha WAV, FLAC ou MP3.

Tudo pode ser desfeito com `Ctrl+Z` (e refeito com `Ctrl+Shift+Z`). O arquivo original nunca é
alterado: o Dawvas só guarda "deste ponto até aquele, com tal volume".

---

## Faixas e clips

Cada faixa é uma linha da timeline; o que fica nela são **clips** (pedaços de áudio). O cabeçalho
da faixa, à esquerda, tem o nome, **M** (mudo), **S** (solo: só ela toca), o volume e o pan
(o knob: esquerda/direita). A faixa selecionada fica amarela: é a dos pedais lá embaixo e a que
os atalhos de faixa usam.

### Trabalhando com as faixas

<img src="docs/img/menu_faixa.png" alt="Menu da faixa: nova, duplicar, renomear, mover, apagar" align="right" width="230">

Pelo menu **Track** ou com o **botão direito no cabeçalho** da faixa:

- **Nova faixa** (`Ctrl+T`): uma faixa vazia logo abaixo da selecionada. Arraste arquivos ou
  clips para dentro dela.
- **Duplicar faixa** (`Ctrl+Shift+D`): uma cópia logo abaixo, com os mesmos clips, pedais (com os
  mesmos ajustes), volume e pan. Bom para testar outro efeito sem perder o original.
- **Renomear** (`F2`).
- **Mover**: arraste o cabeçalho para cima ou para baixo, ou `Alt+↑` / `Alt+↓`.
- **Apagar faixa** (`Ctrl+Delete`): some com clips e pedais; `Ctrl+Z` traz de volta igual.
- **Congelar faixa**: veja [Congelar](#congelar-faixa-quando-o-computador-não-dá-conta).

<br clear="right">

### Editando os clips

| Para... | Faça |
|---|---|
| Mover | Arraste o clip (até para outra faixa) |
| Selecionar vários | `Shift` + clique, ou arraste um retângulo no fundo |
| Cortar | Playhead no lugar e `Ctrl+E` (corta os selecionados; sem seleção, tudo o que está sob o playhead) |
| Apagar | `Delete` |
| Duplicar | `Ctrl+D` (a cópia vem logo depois) |
| Aparar o começo ou o fim | Arraste a borda do clip |
| Fade de entrada / saída | Arraste os quadradinhos nos cantos de cima do clip |
| Volume do clip | `Alt` + arrastar na vertical, ou botão direito → **Ganho do clipe...** |
| Alinhar na batida | `G` liga a grade: os clips grudam nos compassos e nas bordas de outros clips. Ajuste o BPM e o compasso na barra de cima |

**Botão direito num clip** abre mais opções: **Normalizar** (sobe o volume até o pico ficar em
-1 dB), **Inverter** (toca de trás para frente), **Renomear**, **Cor**, Separar voz e instrumento,
Criar bateria, e **Localizar arquivo...** se o arquivo original mudou de lugar (o clip fica
vermelho).

Zoom: `Ctrl` + roda do mouse. Rolar: roda (para os lados) e `Shift` + roda (para cima e para baixo).

## Tocar, loop, metrônomo e marcadores

- `Espaço` toca e para; `Home` volta ao início.
- **Loop** (`L`): arraste na metade de cima da régua para marcar o trecho; com o loop ligado ele
  toca esse trecho sem parar.
- **Metrônomo** (`K`): segue o BPM e o compasso do projeto, com o 1º tempo mais forte. O volume
  fica ao lado do botão. Ele só toca para você: nunca vai para o arquivo exportado.
- **Marcadores** (`;`): uma bandeirinha numerada onde está o playhead. Clique nela para voltar ao
  ponto; botão direito remove.
- **Limitador** (ligado de fábrica): segura o master em -1 dB, para nada estourar nem machucar o
  ouvido. Abaixo disso ele não muda nada no som.

## Pedais de efeito

Cada faixa tem até **6 pedais**, como num pedalboard de chão. Selecione a faixa e use **+ pedal**.

![Os pedais do violão: EQ 8, ESPREMEDOR, MÉDICO & MONSTRO, ECO DIGITAL e CÁLICE](docs/img/pedais.png)

- **Knob**: arraste para cima/baixo (ou use a roda). `Shift` = ajuste fino; dois cliques = valor
  padrão.
- **Footswitch** (o botão redondo embaixo): liga e desliga; o LED vermelho acende.
- **Tecla** (a caixinha de texto sob o nome): clique para trocar a opção.
- **Ordem**: arraste o pedal para o lado. **Botão direito**: remover, salvar e carregar presets.
- Dá para mexer em tudo com a música tocando, sem estalos.

| Pedal | Para que serve | Controles |
|---|---|---|
| **EQ 8** | Equalizador de 8 bandas: tirar o grave embolado, dar brilho, cortar uma frequência chata | Arraste a bolinha numerada (frequência e ganho); roda = largura; 2 cliques liga/desliga a banda; botão direito escolhe o tipo (corta-graves, prateleira, sino, rejeita, corta-agudos); os quadradinhos 1–8 ligam e desligam |
| **ESPREMEDOR** | Compressor (estilo Dyna Comp): deixa o volume mais parelho, o dedilhado fraco aparece | COMPRESSÃO, ATAQUE (lento deixa passar a palhetada), VOLUME |
| **Drive** | Saturação simples e leve | DRIVE, TOM, VOLUME |
| **MÉDICO & MONSTRO** | Dois drives num pedal (estilo Jekyll & Hyde). MÉDICO: saturação suave que deixa o grave limpo. MONSTRO: distorção pesada. Os dois ligados = em série | Um footswitch por lado. MÉDICO: DRIVE, TOM, VOLUME. MONSTRO: DRIVE, GRAVE, AGUDO, VOLUME |
| **ECO DIGITAL** | Delay (estilo DD-5): as repetições vão escurecendo | E.LEVEL (volume do eco), F.BACK (quantas repetições), D.TIME (tempo), MODO (normal / modulado); tecla **sync**: livre, 1/4, 1/8 ou 1/8 pontuada do BPM |
| **CÁLICE** | Reverb (estilo Holy Grail): sala, ambiente | REVERB (quantidade), DURAÇÃO (0,6 a 8 s), TOM (cauda mais escura ou clara); tecla **tipo**: salão, placa ou mola |

## Limpeza de voz e de violão

<img src="docs/img/pedais_voz.png" alt="LIMPA VOZ e AFINADOR na faixa de voz" align="right" width="330">

Dois pedais especiais, que entram sempre em primeiro na faixa (um por faixa):

- **LIMPA VOZ**: tira o ruído de fundo (RUÍDO), abaixa as respirações (RESPIRO) e o "s" estridente
  (SIBILÂNCIA).
- **LIMPA VIOLÃO**: tira o chiado (RUÍDO), o rangido do dedo na corda (RANGIDO) e o zumbido de
  tomada (ZUMBIDO), sem cortar a cauda das notas.

Eles processam o arquivo inteiro em segundo plano: o LED fica **laranja** e aparece "limpando...
N%"; enquanto isso continua tocando o som de antes. A tecla **ouvir: o que sai** toca só o que
está sendo tirado, para você ajustar sem exagerar. Depois de pronto, tocar não custa nada de CPU.

<br clear="right">

## Afinador de voz

O pedal **AFINADOR** puxa cada nota cantada para a nota certa do tom, mantendo o seu vibrato e os
seus deslizes (não fica com voz de robô). Ao colocar o pedal, o Dawvas **descobre o tom** sozinho
(ouvindo a voz e as outras faixas) e abre o **editor de notas**:

![Editor de notas do afinador: cinza é o que foi cantado, azul o que vai soar](docs/img/afinador.png)

- **Cinza** = o que você cantou; **azul** = o que vai soar; cada nota é um bloco (**verde** = já
  estava certa, **laranja** = foi corrigida).
- **Arraste um bloco** para cima ou para baixo para escolher outra nota.
- **2 cliques** num bloco: não corrigir essa nota. **Botão direito**: voltar ao automático (e ver
  quantos cents ela estava fora).
- No alto: **Tom**, **Escala** (maior, menor, cromática), **Correção** (100% = na nota; 50% =
  metade do caminho, mais natural) e **Tolerância** (notas mais perto que isso ficam como estão).
- Fechou o editor? Dois cliques no pedal abrem de novo.

Use numa faixa só de voz (uma gravação sua, ou a voz separada abaixo). Se o tom detectado estiver
errado, ele avisa "pouca certeza": escolha o tom certo no editor.

## Separar voz e instrumento

Botão direito num clip → **Separar voz e instrumento...** → duas faixas novas logo abaixo, **Voz**
e **Violão/Guitarra**, no lugar exato; a original fica muda. As duas somadas dão exatamente o
original.

Usa inteligência artificial (o modelo Mel-Band Roformer) e é **opcional**: o modelo e as
bibliotecas somam vários GB, então ele só funciona rodando o Dawvas pelo Python (veja
[Para desenvolvedores](#para-desenvolvedores)) com `pip install -e ".[stems]"`. Na primeira vez
baixa o modelo (913 MB). Uma música de 3 minutos leva uns 15 minutos num i5, em segundo plano:
dá para continuar usando o app, e o andamento aparece embaixo, com um botão Cancelar.

## Criar bateria a partir do violão

Botão direito num clip de violão → **Criar bateria (segue o violão)** → quatro faixas novas:
**Bumbo, Caixa, Chimbal e Prato**, uma por peça para você mixar. A bateria segue o seu andamento
mesmo se você tocou sem metrônomo e acelerou ou atrasou, e para onde o violão para.

Se ela entendeu errado, botão direito num clip da bateria → **Bateria**: **metade do tempo**,
**dobro do tempo** ou **deslocar o "1"** (quando o bumbo cai no lugar da caixa). Leva uns 3 segundos.

## Congelar faixa (quando o computador não dá conta)

Se aparecerem estalos com muitos pedais, use **Track → Congelar track** nas faixas prontas: os
pedais são gravados num arquivo uma vez e a faixa passa a tocar esse arquivo, quase sem custo.
Volume, pan, mute e solo continuam funcionando. **Descongelar** devolve os pedais para você mexer.

## Salvar e exportar

- `Ctrl+S` salva o projeto (`.dawvas`). Ele guarda onde estão os arquivos, não uma cópia deles:
  mantenha os áudios na mesma pasta do projeto para poder levar tudo junto.
- O Dawvas **salva sozinho a cada 2 minutos**; se fechar de repente, ao abrir ele oferece
  recuperar.
- `Ctrl+R` **exporta**: WAV 24 bits, FLAC ou MP3; o projeto inteiro ou só o trecho do loop; e,
  se quiser, também **um arquivo por faixa** (stems), para levar para outro programa. O som é
  idêntico ao que você ouve no app.

## Atalhos

`F1` mostra esta lista dentro do app.

| Atalho | Ação |
|---|---|
| `Espaço` | Tocar / parar |
| `Home` | Playhead para o início |
| `L` / `K` / `G` | Loop / metrônomo / grade |
| `;` | Marcador no playhead |
| `Ctrl+E` | Cortar no playhead |
| `Ctrl+D` | Duplicar clip |
| `Delete` | Apagar clips selecionados |
| `Ctrl+Z` / `Ctrl+Shift+Z` | Desfazer / refazer |
| `M` / `S` | Mute / solo da faixa selecionada |
| `Ctrl+T` | Nova faixa vazia |
| `Ctrl+Shift+D` | Duplicar faixa |
| `F2` | Renomear faixa |
| `Alt+↑` / `Alt+↓` | Mover faixa |
| `Ctrl+Delete` | Apagar faixa |
| `Ctrl+N` / `Ctrl+O` | Novo projeto / abrir |
| `Ctrl+S` / `Ctrl+Shift+S` | Salvar / salvar como |
| `Ctrl+I` | Importar áudio ou vídeo |
| `Ctrl+R` | Exportar |
| `Ctrl+,` | Preferências (saída de áudio, buffer) |
| `Ctrl` + roda | Zoom |

## Problemas comuns

- **Não sai som**: em **Editar → Preferências**, escolha a saída de áudio certa. No Windows o
  Dawvas prefere o WASAPI (menos atraso).
- **Estalos ao tocar**: nas Preferências, aumente o buffer (2048), ou congele as faixas prontas.
- **Clip vermelho, "arquivo não encontrado"**: o áudio mudou de lugar. Botão direito no clip →
  **Localizar arquivo...**.
- **Versão portátil não abre**: você precisa extrair o zip primeiro (botão direito → Extrair
  tudo); o `Dawvas.exe` não funciona de dentro do zip nem sozinho, longe da pasta `_internal`.
- **"Separar voz e instrumento" só mostra uma explicação**: o separador não vem nos instaladores;
  veja [Separar voz e instrumento](#separar-voz-e-instrumento).

### Onde ficam os arquivos

Tudo o que o Dawvas gera fica em `~/.dawvas/` (no Windows, `C:\Users\<você>\.dawvas\`). Seus
arquivos originais nunca são alterados.

| Pasta | O que tem |
|---|---|
| `cache/` | Áudio decodificado e as limpezas. Pode apagar: é refeito quando precisar |
| `stems/`, `drums/`, `frozen/`, `reversed/` | Separações, baterias, faixas congeladas e clips invertidos. Os projetos apontam para esses arquivos: **não apague** |
| `models/` | O modelo do separador |
| `presets/` | Presets dos pedais |

---

## Para desenvolvedores

### Rodar pelo Python

Python 3.12 ou mais novo. No Linux, antes: `sudo apt install libportaudio2`.

```bash
python -m venv .venv
.venv\Scripts\activate             # Windows (Linux/macOS: source .venv/bin/activate)
pip install -e ".[dev]"            # o app + pytest + ruff
pip install -e ".[dev,stems]"      # + o separador de voz (vários GB)

python -m dawvas                   # abre o app (ou: python -m dawvas projeto.dawvas)
python -m dawvas --debug           # + medidor de CPU do áudio e estalos na barra de status
pytest -q                          # testes
ruff check . && ruff format .      # lint e formatação
python scripts/bench_engine.py     # desempenho do motor (8 faixas x 3 pedais)
```

Como o código é organizado (modelo, áudio e interface separados; a thread de áudio nunca espera
a interface) e as regras do projeto: [`CLAUDE.md`](CLAUDE.md). O histórico e as medições de cada
etapa: [`docs/ROADMAP.md`](docs/ROADMAP.md).

### Gerar os instaladores

Cada sistema gera o seu (o PyInstaller não gera um app de Windows rodando no Mac):

```bash
pip install -e ".[build]"
python scripts/build.py            # app + instalador do sistema atual em dist/ (--no-installer: só o app)
```

- **Windows**: o instalador precisa do [Inno Setup 6](https://jrsoftware.org/isdl.php); o zip
  portátil sai junto.
- **Linux**: o AppImage precisa do `appimagetool` (indique em `APPIMAGETOOL`) e do `libportaudio2`.
- **macOS**: o `.dmg` sai direto.

No GitHub é automático: a cada push o workflow `tests` roda os testes no Windows, macOS e Linux;
uma tag de versão (`git tag v1.2.0 && git push --tags`) faz o workflow `build` gerar todos os
arquivos e publicá-los em Releases. A página de download (`site/`) é publicada pelo workflow `pages`.

## Licença

GPLv3 (veja [`LICENSE`](LICENSE)). O Dawvas usa o `pedalboard` do Spotify, que é GPLv3. A fonte
Comic Neue está sob a licença OFL (`src/dawvas/assets/fonts/OFL.txt`).
