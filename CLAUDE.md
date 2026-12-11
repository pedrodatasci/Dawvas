# Dawvas

DAW simples, feita do zero em Python, pensada para rodar liso num notebook modesto
(Intel i5, 16 GB de RAM, GPU integrada). Visual minimalista e "tosco" de propósito
(como se tivesse sido desenhado no Paint), para gastar CPU com áudio e não com interface.

O plano de execução completo, com marcos e checklists, está em @docs/ROADMAP.md.
Trabalhe sempre no marco atual do roadmap e marque os itens `[x]` quando concluir.

---

## Stack (decidida, não trocar sem conversar)

| Camada | Escolha | Por quê |
|---|---|---|
| Linguagem | Python 3.12 | Estável e suportado por todas as libs abaixo |
| GUI | PySide6 (Qt 6), widgets próprios com `QPainter` | Drag & drop do sistema, atalhos, undo (`QUndoStack`) prontos; leve em iGPU |
| Saída de áudio | `sounddevice` (PortAudio) | Callback em thread própria, simples |
| DSP / efeitos | `pedalboard` (Spotify, núcleo JUCE em C++) + `numpy` | Reverb, Delay, filtros, Convolution prontos e rápidos; solta o GIL |
| Leitura de arquivos | `pedalboard.io.AudioFile` (wav, aiff, flac, ogg, mp3) + `ffmpeg` via `imageio-ffmpeg` (m4a, aac, opus, wma, e áudio de vídeos mp4/mov/mkv/webm) | Cobre praticamente tudo sem instalar nada no sistema |
| Stem split | `audio-separator[cpu]` com o modelo Mel-Band Roformer de voz (torch), **dependência opcional** `dawvas[stems]` | Roda em CPU; isolado em outro processo; escolhido no ouvido (os MDX deixavam o violão na voz) |
| Testes | `pytest` | |
| Lint/format | `ruff` (check + format) | |
| Empacotamento | PyInstaller + Inno Setup (Windows), .dmg (macOS), .deb e AppImage (Linux) | Um instalador por sistema, gerado no próprio sistema (GitHub Actions) |

> Licença: `pedalboard` é GPLv3. Se o Dawvas for distribuído, ele precisa ser GPLv3 também.

## Comandos

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"            # app + pytest + ruff
pip install -e ".[dev,stems]"      # + separador de stems (instalação pesada)

python -m dawvas                   # rodar o app
python -m dawvas --debug           # mostra overlay de CPU do callback / xruns
pytest -q                          # testes
ruff check . && ruff format .      # lint + formatação
python scripts/bench_engine.py     # benchmark do motor (ver "Orçamento de performance")
pip install -e ".[build]" && python scripts/build.py   # app + instalador do sistema atual, em dist/
python scripts/make_icon.py        # redesenha assets/icon.png e icon.ico
```

## Estrutura do projeto

```
src/dawvas/
  __main__.py            # entrypoint
  app.py                 # cria QApplication, MainWindow, AudioEngine
  model/                 # estado puro (sem Qt, sem áudio)
    project.py           # Project, Source, Track, Clip, FxSlot
    commands.py          # comandos puros redo/undo: adicionar, mover, remover, parâmetros
    pedals.py            # comandos de pedais: adicionar, remover, reordenar, girar knob
    edit.py              # edição de clips: cortar, duplicar, apagar, trim, fades, ganho
    freeze.py            # congelar/descongelar track (guarda clips e pedais originais em Track.frozen)
    tracks.py            # faixas: nova (vazia), duplicar (cópia de clips e pedais), apagar, mover
    clip_props.py        # renomear, cor, normalizar, inverter (o clip aponta para o trecho invertido)
    serialization.py     # .dawvas (JSON) <-> modelo
  audio/
    engine.py            # stream sounddevice + callback + transporte
    mixer.py             # clips -> tracks -> master (buffers pré-alocados), medidores, limitador
    decode.py            # import de qualquer formato -> float32 no cache
    devices.py           # host API / dispositivo de saída (WASAPI no Windows)
    peaks.py             # waveform em mipmaps (min/max), calculado em background
    snapshot.py          # modelo -> MixSnapshot imutável (volume, pan -3 dB, mute/solo, micro-fades)
    render.py            # bounce/export offline (usa o mesmo Mixer, mesmo bloco)
    metronome.py         # clique gerado uma vez; o motor só soma pedaços (nunca no export)
  fx/
    base.py              # classe Effect: params, process(block), reset()
    params.py            # Param com suavização (anti "zipper noise")
    chain.py             # FxChain (cadeia da track) e EffectBank (um Effect vivo por FxSlot)
    drive.py             # Drive simples (tanh)
    delay.py             # ECO DIGITAL (estilo DD-5): cabeça de leitura que desliza, repetições escurecem, modulado
    compressor.py        # ESPREMEDOR (estilo Dyna Comp): pedalboard.Compressor preparado uma vez (senão esquece o envelope)
    twin_drive.py        # MÉDICO & MONSTRO (estilo Jekyll & Hyde): Tube Screamer + distorção, 4x oversampling
    filters.py           # sosfilt rápido (núcleo do scipy, sem a checagem de 40 µs por chamada); estado por canal
    oversample.py        # 4x com elípticos e estado; um take mono roda uma vez só
    eq.py                # EQ 8: 8 bandas (Audio EQ Cookbook) num sosfilt; crossfade ao trocar tipo
    reverb.py            # CÁLICE (estilo Holy Grail): salão, placa, mola
    fdn.py               # salão/placa: 8 linhas de atraso com mistura ortogonal, em pedaços vetorizados
    spring.py            # mola: laço com cadeia de allpass dispersiva
  clean/                 # pedais OFFLINE: limpeza e afinador (processam o arquivo inteiro em background)
    stft.py              # STFT sqrt-Hann 75 % (reconstrução perfeita), em blocos de quadros
    noise.py             # piso de ruído que acompanha a gravação no tempo (mínimo, sem os trechos com altura)
    common.py            # o que todo limpador usa: passada de máscaras na STFT, perfil quieto, portão
    voice.py             # LIMPA VOZ: ruído, respiração, sibilância
    guitar.py            # LIMPA VIOLÃO: ruído (fecha devagar), rangido de dedo, zumbido
    hum.py               # acha a série de 50/60 Hz e tira cada linha como senoide (mediana)
    tuner.py             # AFINADOR: tom, correção, tolerância; Plan (o que o editor desenha), offline
    pitch.py             # altura da voz (YIN, 16 kHz, quadros de 5 ms), sabe o que não é canto
    notes.py             # notas da curva (Viterbi), alvo e deslocamento constante por nota
    shift.py             # Rubber Band (pedalboard): deslocamento FIXO por nota, degraus entre notas (a curva estala)
    key.py               # tom pela voz (Krumhansl) e afinação da banda pelas outras faixas
  stems/
    __init__.py          # modelo escolhido, pastas ~/.dawvas/models e ~/.dawvas/stems
    worker.py            # roda audio-separator em processo separado (2 threads tocando, quase todas parado);
                         # pedaços de 11 s do modelo sobrepostos 2 s (colados ponta a ponta estalavam)
  drums/                 # BATERIA: segue um violão tocado sem clique
    __init__.py          # peças (faixas/arquivos), pasta ~/.dawvas/drums, nome das variantes (tempo, "1")
    onsets.py            # força dos ataques, andamento, rastreador de tempos (programação dinâmica)
    grid.py              # Grid: tempos no começo de cada batida, o "1" (troca de acorde), onde o violão toca
    kit.py               # sons sintetizados e o ritmo: uma faixa mono por peça
  ui/
    main_window.py
    menus.py             # barra de menus
    project_files.py     # novo/abrir/salvar, autosave a cada 2 min, recuperação, importar áudio, exportar
    stems.py             # StemSplitter: menu do clip, QProcess do worker, progresso/cancelar, tracks novas
    drums.py             # DrumMaker: "Criar bateria" e o submenu Bateria (metade/dobro/deslocar o "1")
    freezer.py           # TrackFreezer: render da track (antes do fader) até a cauda sumir, em background
    tracks.py            # TrackActions: menu Track e botão direito no cabeçalho (nova, duplicar, renomear, mover, apagar)
    cleaning.py          # CleanPool: roda os pedais offline em etapas, 1 thread, cache em cache/clean/
    tuning.py            # KeyDetector: "Detectar tom" do AFINADOR em segundo plano
    tuner_editor.py      # janela do AFINADOR (estilo ReaTune): controles, análise em background
    tuner_view.py        # piano roll: cantado, ouvido, blocos de nota (arrastar, 2 cliques)
    export_dialog.py     # Ctrl+R: formato, trecho, stems; render em background
    meters.py            # medidores de pico (track e master)
    preferences.py       # diálogo de preferências (saída de áudio, buffer) + QSettings
    transport.py         # tocar/parar e relógio
    undo.py              # embrulha os comandos puros do model/ em QUndoCommand
    clip_actions.py      # Ctrl+E / Ctrl+D / Delete / ganho: menu Editar e menu do clip
    clip_extras.py       # menu do clip: Normalizar, Inverter (WAV em ~/.dawvas/reversed/), Renomear, Cor
    metronome.py         # botão/atalho K e volume do metrônomo (preferência, não projeto)
    shortcuts_help.py    # F1: a lista gerada de shortcuts.SHEET
    sources.py           # SourcePool: decodifica em background, guarda arrays e peaks
    tosco.py             # traço "de Paint": linhas tremidas, paleta chapada, fonte manuscrita
    shortcuts.py         # fonte única dos atalhos
    sketch_test.py       # tela de teste do traço (Ajuda → Teste do traço...)
    timeline/            # view (zoom/scroll/loop), ticks/grade, snap, régua, cabeçalhos,
                         # canvas de clips, drag (trim/fade/ganho), waveform
    pedals/              # rack.py (PedalRack), pedal.py (PedalWidget), eq.py (EqWidget, a curva),
                         # twin.py (MÉDICO & MONSTRO: duas metades, dois footswitches),
                         # knob.py, footswitch.py,
                         # presets.py (~/.dawvas/presets/<pedal>/)
  assets/skins/          # PNGs opcionais desenhados no Paint (sobrescrevem o desenho procedural)
  assets/fonts/          # Comic Neue (OFL)
  assets/icon.png, .ico  # ícone (gerado por scripts/make_icon.py)
tests/
scripts/bench_engine.py
scripts/build.py, dawvas_entry.py, make_icon.py   # build.py chama pack_windows/macos/linux.py
scripts/installer/      # dawvas.iss (Inno Setup), dawvas.desktop, dawvas-mime.xml
                        # (pack_windows.py também gera o zip portátil Dawvas-windows-portatil.zip)
.github/workflows/      # tests.yml (3 sistemas a cada push), build.yml (instaladores numa tag v*)
docs/ROADMAP.md
```

## Regras de arquitetura (importantes)

### Thread de áudio é sagrada
O callback do `sounddevice` roda numa thread de tempo real. Dentro dele **nunca**:
- fazer I/O (arquivo, rede, `print`, `logging`);
- alocar arrays grandes (use buffers pré-alocados no `mixer`; `np.add(a, b, out=buf)`);
- esperar lock que a UI possa segurar;
- tocar em objetos Qt;
- iterar sobre a lista de clips inteira: use um índice por track ordenado por início.

Comunicação UI → áudio: **uma fila de comandos** (`queue.SimpleQueue`) lida no início de cada bloco.
Comunicação áudio → UI: valores simples (posição, picos dos medidores) que a UI lê num `QTimer` de ~30 fps.
Mudança de parâmetro de efeito: a UI escreve o alvo; o áudio aplica no começo do bloco, com suavização.

### Modelo, áudio e UI separados
- `model/` não importa Qt nem `sounddevice`. É testável com `pytest` puro.
- Toda edição do usuário vira um comando em `model/commands.py` (Python puro, com `redo`/`undo`), empurrado no `QUndoStack` via `ui/undo.py`. Nada de editar o modelo direto pela UI.
- Depois de cada comando, o motor recebe um **snapshot imutável** do que precisa tocar (troca atômica de referência).

### Edição não destrutiva
- `Clip` = `source_id`, `source_offset`, `length`, `start` (na timeline), `gain`, `fade_in`, `fade_out`.
- Cortar (`Ctrl+E`) gera dois clips apontando para a mesma fonte. Nunca reescrever o arquivo original.
- Fontes são decodificadas uma vez para `float32` na taxa do projeto e guardadas em `~/.dawvas/cache/` como `.npy` (abertas com `mmap`). O cache é único para todos os projetos (a chave é o conteúdo do arquivo): funciona antes de o projeto ter nome, não decodifica duas vezes a mesma música e não suja a pasta do projeto.

### Convenções de áudio
- Formato interno: `np.float32`, shape `(channels, frames)` (mesmo layout do `pedalboard`).
- Taxa do projeto padrão: 48000 Hz. Tudo é reamostrado no import.
- Mono é tratado como estéreo na mixagem (duplicado), mas guardado mono no cache.
- Todo efeito precisa funcionar em blocos: processar em blocos tem que dar o mesmo resultado que processar tudo de uma vez (existe teste para isso).
- Efeitos `pedalboard` em tempo real: chamar com `reset=False`.

### UI leve
- Fundo e partes estáticas dos pedais são desenhados **uma vez** num `QPixmap` (cache); por frame só redesenha ponteiro de knob, LED e playhead.
- Timeline: desenha só a área visível; a waveform usa o nível de mipmap adequado ao zoom.
- Nada de animação contínua, sombras, blur ou transparência pesada.
- Redesenho do playhead: `update(rect)` só na faixa que mudou.

## Orçamento de performance (critério de aceite da V1)
- 8 tracks estéreo, cada uma com 3 pedais: tocar sem estalos com buffer de 1024 a 48 kHz.
- O callback deve usar **< 50%** do tempo do bloco em média (o `--debug` mostra isso).
- CPU com o app parado: < 3%.
- Abrir um projeto de 10 faixas de 4 min: < 3 s com o cache pronto.
- Se algo estourar o orçamento, a primeira saída é **Freeze de track** (renderiza a track com efeitos e toca o arquivo).

## Estilo de código
- Identificadores, comentários e docstrings em **inglês**; textos da interface em **português (pt-BR)**.
- Type hints em tudo; `dataclass(slots=True)` para o modelo.
- Funções de DSP puras e vetorizadas com numpy (sem loop Python por amostra).
- Sem abstrações "para o futuro". Resolver o caso da V1 e pronto.
- Arquivos pequenos (até ~300 linhas); se crescer, quebrar.

## Definição de pronto (vale para toda tarefa)
1. Funciona no app (testado manualmente: descreva como testar no resumo).
2. `pytest -q` e `ruff check .` passando.
3. Se mexeu em `audio/` ou `fx/`: rodou `scripts/bench_engine.py` e o callback continua dentro do orçamento.
4. Item marcado como `[x]` em `docs/ROADMAP.md`.

## Atalhos (fonte única: `ui/shortcuts.py`)
| Atalho | Ação |
|---|---|
| `Espaço` | Play / Stop |
| `Ctrl+E` | Cortar clip na posição do playhead (selecionados; se nada selecionado, todos sob o playhead) |
| `Delete` | Apagar clips selecionados |
| `Ctrl+D` | Duplicar clip selecionado logo depois dele |
| `Ctrl+Z` / `Ctrl+Shift+Z` | Desfazer / Refazer |
| `Ctrl+N` / `Ctrl+O` | Novo projeto / Abrir projeto |
| `Ctrl+S` / `Ctrl+Shift+S` | Salvar projeto / Salvar como |
| `Ctrl+I` | Importar áudio ou vídeo |
| `Ctrl+R` | Exportar mixagem |
| `L` | Liga/desliga loop |
| `K` | Liga/desliga metrônomo |
| `;` | Marcador no playhead |
| `G` | Liga/desliga snap na grade |
| `M` / `S` | Mute / Solo da track selecionada |
| `Ctrl+T` | Nova faixa vazia (abaixo da selecionada) |
| `Ctrl+Shift+D` | Duplicar a faixa selecionada (clips, pedais, volume, pan) |
| `F2` | Renomear a faixa selecionada |
| `Alt+↑` / `Alt+↓` | Mover a faixa selecionada (ou arrastar o cabeçalho) |
| `Ctrl+Delete` | Apagar a faixa selecionada |
| `Home` | Playhead para o início |
| `Ctrl+roda do mouse` | Zoom horizontal |
| `F1` | Tela de atalhos |

## O que NÃO entra na V1
MIDI, hospedagem de VST, automação de parâmetros, time-stretch/pitch-shift de clips, monitoração
ao vivo do microfone passando pelo amp, múltiplas taxas de amostragem por projeto. (Ver "Depois da V1"
no roadmap.) Exceções aprovadas: o AFINADOR de voz (pitch-shift offline, só da voz) e a BATERIA
inferida de um violão (renderizada como áudio, sem MIDI).
