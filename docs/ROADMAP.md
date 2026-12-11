# Dawvas — Roadmap da V1

Cada marco termina com algo que dá para **abrir e usar**. Faça na ordem; não comece um marco
antes do critério de aceite do anterior estar ok. Regras gerais e arquitetura: ver `CLAUDE.md`.

Legenda: `[ ]` a fazer · `[x]` feito · `(opcional)` só se sobrar tempo no marco

---

## M0 — Esqueleto do projeto
**Objetivo:** abrir uma janela vazia do Dawvas com o ambiente de desenvolvimento pronto.

- [x] `pyproject.toml` com extras `dev` (pytest, ruff) e `stems` (audio-separator[cpu])
- [x] Dependências base: `PySide6`, `numpy`, `sounddevice`, `pedalboard`, `imageio-ffmpeg`, `scipy`
- [x] Estrutura de pastas de `CLAUDE.md` com `__init__.py`
- [x] `python -m dawvas` abre `MainWindow` (título "Dawvas", menu Arquivo/Editar/Ajuda)
- [x] Flag `--debug` (por enquanto só ativa logging em nível DEBUG)
- [x] `ruff` configurado; `pytest` rodando com 1 teste trivial
- [x] `ui/tosco.py` com os primitivos de desenho "de Paint":
  - `wobbly_line(p, a, b, seed)` — linha com tremida leve e **determinística** (mesmo seed, mesmo desenho)
  - `wobbly_circle`, `wobbly_rect`, `scribble_fill` (preenchimento chapado meio "vazando" da borda)
  - paleta chapada do Paint (vermelho puro, amarelo, azul, preto, cinza, branco)
  - fonte: uma fonte manuscrita com licença livre (ex.: Comic Neue, OFL) embutida em `assets/fonts/`

**Aceite:** a janela abre em menos de 2 s e há uma tela de teste que desenha um pedal falso com os primitivos.

---

## M1 — Motor de áudio e transporte
**Objetivo:** tocar um arquivo de áudio com play/stop e playhead andando.

- [x] `audio/decode.py`
  - formatos via `pedalboard.io.AudioFile`: wav, aiff, flac, ogg, mp3
  - demais formatos e vídeos (m4a, aac, opus, wma, mp4, mov, mkv, webm) via `ffmpeg` do `imageio-ffmpeg` → wav float32 temporário
  - reamostrar para a taxa do projeto (48 kHz) e salvar `.npy` em `~/.dawvas/cache/<hash-do-arquivo>.npy` (cache único, ver CLAUDE.md)
  - roda em `QThreadPool` (não trava a UI); sinal de progresso
- [x] `audio/engine.py`
  - `sounddevice.OutputStream`, blocksize configurável (padrão 1024), latência `high`
  - no Windows, preferir a host API **WASAPI** quando existir
  - transporte: play, stop, seek, posição em frames (lida pela UI)
  - fila de comandos UI → áudio (`queue.SimpleQueue`)
- [x] `audio/mixer.py` com buffers pré-alocados, somando clips → tracks → master
- [x] Medidor de CPU do callback (tempo gasto / tempo do bloco) e contador de xruns, visíveis com `--debug`
- [x] Diálogo simples de preferências: dispositivo de saída, tamanho de buffer
- [x] `scripts/bench_engine.py`: mixa N tracks sintéticas sem placa de som e mede o tempo por bloco

**Aceite:** abrir um mp3 e um mp4 pelo menu; tocar, parar e voltar, sem estalos, com buffer 1024.

---

## M2 — Timeline com drag & drop
**Objetivo:** o "básico de DAW": várias tracks, arrastar arquivos e mover clips.

- [x] Modelo: `Project`, `Track` (nome, volume, pan, mute, solo, cadeia de efeitos), `Clip`
- [x] Widget de timeline próprio (`QWidget.paintEvent`, desenha só o que está visível)
  - régua com tempo (mm:ss) e compassos (quando houver BPM)
  - cabeçalho da track: nome, botões M / S, slider de volume, knob de pan
  - playhead; clique na régua move o playhead
- [x] **Arrastar arquivos do Explorer/Finder** para a timeline:
  - soltar numa track existente: clip começa onde soltou
  - soltar na área vazia abaixo das tracks: cria track nova
  - vários arquivos de uma vez: um por track, alinhados no mesmo tempo
  - enquanto decodifica, o clip aparece com o texto "carregando..."
- [x] Mover clips arrastando (inclusive para outra track); seleção com clique / Shift+clique / retângulo
- [x] Waveform: `audio/peaks.py` gera mipmaps de min/max (256, 1024, 4096 amostras por ponto) em background, cacheado junto do `.npy`
- [x] Zoom horizontal (Ctrl+roda), scroll horizontal (roda) e vertical (Shift+roda)
- [x] Altura de track fixa na V1 (sem redimensionar)

**Aceite:** arrastar 4 arquivos de formatos diferentes, organizar em tracks, tocar tudo junto; a UI continua fluida com zoom máximo e mínimo.

---

## M3 — Edição
**Objetivo:** cortar e arrumar clips com segurança (tudo desfazível).

- [x] `QUndoStack` + comandos em `model/commands.py` para tudo abaixo
- [x] **`Ctrl+E` = cortar na posição do playhead**
  - clips selecionados sob o playhead; se nenhum selecionado, todos os clips sob o playhead
  - corte gera dois clips, não destrutivo; os dois ficam selecionados
- [x] Apagar (`Delete`), duplicar (`Ctrl+D`)
- [x] Aparar bordas (trim) arrastando o início/fim do clip
- [x] Fade in / fade out arrastando um quadradinho no canto superior do clip (curva equal-power)
- [x] Ganho do clip (arrastar verticalmente com Alt, ou campo no menu de contexto)
- [x] Grade e snap (`G`): BPM e compasso do projeto, snap na grade e nas bordas de outros clips
- [x] Loop (`L`): arrastar na régua define a região; transporte respeita o loop
- [x] Anti-clique: micro-fade de 64 amostras automático em toda borda de clip
- [x] Testes: split no meio, split na borda (não faz nada), split + undo devolve o estado idêntico, trim não passa do tamanho da fonte

**Aceite:** cortar uma música em 10 pedaços com `Ctrl+E`, reorganizar, desfazer tudo e refazer tudo sem diferença no som.

---

## M4 — Mixer, projeto e exportação
**Objetivo:** salvar o trabalho e tirar um arquivo final.

- [x] Volume, pan (lei de pan -3 dB), mute, solo funcionando no motor (adiantado no M2, junto com os controles do cabeçalho)
- [x] Medidor de pico por track e no master (barra simples, cai devagar)
- [x] Master com limitador opcional (ligado por padrão em -1 dB, para proteger o ouvido)
  - feito com `pedalboard.Compressor` (20:1, ataque 0,5 ms) + `pedalboard.Clipping` em -1 dB:
    o `pedalboard.Limiter` (JUCE) soma ~4,7 dB de ganho e comprime tudo acima de -10 dB;
    este é transparente (bit a bit) abaixo do teto
- [x] Salvar/abrir `.dawvas` (JSON com versão do formato, caminhos relativos ao projeto quando possível)
- [x] Arquivo faltando ao abrir: clip fica vermelho com "arquivo não encontrado" e opção de localizar
- [x] Autosave a cada 2 minutos em `.autosave.dawvas`; ao abrir, oferecer recuperar se for mais novo
- [x] Exportar mixagem (`Ctrl+R`): WAV 24-bit, FLAC, MP3 (via `pedalboard.io.AudioFile`); todo o projeto ou só a região de loop
- [x] Exportar stems: um arquivo por track
- [x] Renderização offline usa **o mesmo código do mixer** (teste: render offline == captura do tempo real)

**Aceite:** fechar e abrir o projeto volta exatamente igual; o export soa igual ao que se ouve no app.

---

## M5 — Pedais: Drive, Delay e Reverb
**Objetivo:** efeitos por track, com cara de pedal desenhado no Paint.

### Framework
- [x] `fx/base.py`: `Effect` com `params`, `process(block) -> block`, `reset()`, `bypass`
- [x] `fx/params.py`: `Param(min, max, default, curve)` com suavização de um polo por bloco
- [x] Cadeia por track (`FxChain`), até 6 slots
  - `fx/chain.py`: `EffectBank` guarda um `Effect` vivo por slot, então o estado (cauda do delay/reverb)
    sobrevive a qualquer edição; a UI só escreve o alvo dos parâmetros e o áudio desliza até ele
- [x] Teste genérico para todo efeito: sem NaN/inf, saída limitada, processar em blocos de 64/512/1024 == processar de uma vez

### Efeitos (DSP)
- [x] **Drive**: HPF 80 Hz → ganho → waveshaper assimétrico `tanh` (vetorizado em numpy) → filtro de tom (low-pass 1–8 kHz) → nível. Knobs: DRIVE, TOM, VOLUME
- [x] **Delay**: `pedalboard.Delay`. Knobs: TEMPO (ms), REPETIÇÕES (feedback), MIX. Botão "sincronizar com BPM" (1/4, 1/8, 1/8 pontuada)
  - feito em numpy (buffer circular com cabeça de leitura que desliza, como fita): o `pedalboard.Delay`
    estala quando o TEMPO muda. Vetorizado em pedaços ≤ 40 ms (o tempo mínimo); repetições até 0,9
- [x] **Reverb**: `pedalboard.Reverb`. Knobs: TAMANHO, ABAFADO (damping), MIX
  - MIX soma o molhado ao seco (o seco fica inteiro, como num pedal de chão)
- [ ] (opcional) Oversampling 2x no Drive só no export, para reduzir aliasing (não feito: fica para o M8 se sobrar tempo)

### Interface "tosca"
- [x] Rack na parte de baixo da janela mostrando os pedais da track selecionada, lado a lado como num pedalboard de chão
  - clicar no cabeçalho (ou num clip) seleciona a track (fundo amarelo); `M` / `S` agem nela (menu Track)
- [x] Arrastar pedal para reordenar; botão "+" abre a escolha de pedal; clique direito → remover
- [x] `PedalWidget`: corpo do pedal com contorno tremido, nome escrito "à mão", 2–3 knobs, footswitch e LED
  - Drive: corpo laranja · Delay: corpo azul · Reverb: corpo verde
- [x] `Knob`: arrastar na vertical muda o valor; Shift = ajuste fino; duplo clique = valor padrão; roda do mouse funciona
- [x] Footswitch: clique liga/desliga (bypass) e acende/apaga o LED
- [x] Skin opcional: se existir `assets/skins/<pedal>.png` (desenhado no Paint de verdade), usa a imagem como corpo e `knob.png` girado com `QTransform` como knob
- [x] Presets por pedal: salvar/carregar JSON em `~/.dawvas/presets/`

Medido: `bench_engine.py` 8 tracks × 3 pedais + limitador, bloco 1024: média 9,6%, máx 25%.
No app de verdade (WASAPI), girando knobs a cada 50 ms durante 10 s: média 20%, pico 49%, 0 xruns.
Render offline com pedais == captura do tempo real (bit a bit, com a cauda) — teste em `test_render.py`.

**Aceite:** 8 tracks com 3 pedais cada tocando sem estalos (orçamento do `CLAUDE.md`); girar knob durante o play não gera chiado/zíper.

---

## M6 — Limpeza de voz (pedal LIMPA VOZ)
**Objetivo:** um pedal que limpa uma gravação de voz: ruído de fundo, respiração e "s" estridente.

> Os três próximos marcos (M6 voz, M7 violão, M8 stems) entraram no lugar do amp, a pedido.

- [x] Pedal **LIMPA VOZ** no rack (corpo amarelo): sempre o 1º da cadeia, um por track, não se arrasta.
  Knobs RUÍDO (0–30 dB, padrão 18), RESPIRO (0–30 dB), SIBILÂNCIA (0–12 dB); tecla "ouvir: limpo / o que sai"
  (só o que está sendo tirado, para ajustar)
- [x] Processa o **arquivo inteiro em segundo plano** (`clean/voice.py`, STFT em numpy/scipy), não em
  tempo real: enxerga a gravação toda (perfil de ruído, respiração antes da frase), custo zero no play,
  sem latência. Uma thread só, para o áudio não engasgar
- [x] Resultado no cache `~/.dawvas/cache/clean/` (chave = conteúdo do arquivo + versão + knobs), limite
  de 2 GB (sai o menos usado). Voltar a um ajuste anterior ou reabrir o projeto é instantâneo
- [x] Ruído: piso de ruído que **acompanha a gravação no tempo** (`clean/noise.py`: mínimo de cada
  frequência numa janela de 3 s, ignorando os momentos com altura definida, para uma nota longa não
  virar "ruído"), nunca abaixo do perfil dos 10 % de quadros mais quietos. Portão espectral suavizado
  (sem "musical noise"); quanto mais RUÍDO, mais rigoroso (também corta o que está só um pouco acima do
  ruído: cauda de sala, ruído que oscila). Passa-altas fixo em 80 Hz (ronco, DC)
  - 1ª versão usava um perfil fixo para o arquivo todo: numa gravação de celular real (ganho automático,
    ruído variando ~20 dB) quase não fazia diferença. Corrigido; teste com ruído que muda de nível
- [x] Respiração: trechos sem altura definida (não cantados/falados), mais baixos que a voz em volta,
  acima do ruído e com ≥ 100 ms (consoantes são mais curtas); baixados com bordas suaves
- [x] Sibilância: quadros com a maior parte da energia acima de 4,5 kHz têm os agudos reduzidos
- [x] Enquanto processa: LED laranja e "limpando... N%" no pedal; o som anterior continua tocando;
  girar um knob reprocessa 0,4 s depois que ele para
- [x] A waveform da track mostra o áudio limpo; o export usa o áudio limpo (e pede para esperar se
  ainda estiver processando)
- [x] Testes com uma voz sintética de partes conhecidas (`tests/voice_take.py`): ruído, respiração,
  sibilância, voz intacta, limpo + "o que sai" == original, cache, troca de knob durante o play

Medido (i5-1235U): 4 min estéreo em ~2,5 s, com 8 tracks e 21 pedais tocando ao mesmo tempo: 0 xruns.
Fala (TTS) + chiado a -42 dB + zumbido de 60 Hz, com os knobs padrão: pausas -12 dB, respirações
-15 dB, nível da fala igual (-0,1 dB).
Gravação real (celular, voz cantada, 109 s), knobs padrão: pausas -16 a -17 dB (antes da correção: -6),
trechos cantados fortes intactos (-0,3 dB). Nota longa e baixa que começa quase no nível do ruído perde
o começo com RUÍDO alto: baixar o knob.
Limite conhecido: ruído na mesma frequência da voz, *durante* a fala, continua lá (limite de todo portão
espectral). Se incomodar, um modelo de IA de denoise (UVR) pode entrar junto com o M8.

**Aceite:** numa gravação de voz real com ruído de fundo e respirações, ligar o pedal e ouvir o fundo
sumir nas pausas e as respirações baixarem sem a voz mudar; o play não estala enquanto processa.
✅ Aceito pelo usuário em 06/12/2026, com uma gravação real de celular (depois da correção do piso de ruído).

---

## M7 — Limpeza de violão (pedal LIMPA VIOLÃO)
**Objetivo:** o mesmo conceito do M6 para violão gravado com microfone.

- [x] Pedal **LIMPA VIOLÃO** (corpo marrom) reaproveitando o M6: segundo plano, cache, "ouvir: o que sai",
  sempre o 1º da cadeia, um limpador por track (voz *ou* violão). Partes comuns em `clean/common.py`
- [x] Ruído de fundo (`clean/guitar.py`): o mesmo piso que acompanha a gravação, mas as parciais das
  cordas são achatadas antes (picos estreitos viram o nível do vale em volta: um acorde soa por segundos,
  mas é feito de linhas finas; ruído é plano) e a janela é de 10 s (um violão quase nunca para).
  Portão mais suave que o da voz e que **fecha devagar** (no máximo 40 dB/s): a cauda das notas não é
  cortada. Passa-altas fixo em 55 Hz (abaixo do Ré da afinação drop D)
- [x] Rangido: o agudo (1,5–8 kHz) subindo > 3 dB acima do que era meio segundo antes, **sem ataque
  nas cordas** (80–1400 Hz) junto (palhetada e batida sempre trazem um ataque embaixo); só o excesso
  sai, até RANGIDO dB
- [x] Zumbido (`clean/hum.py`): acha 50 ou 60 Hz e os harmônicos no espectro do que está lá *o tempo
  todo* (série densa, ≥ 2 harmônicos entre os 4 primeiros; num violão limpo não acha nada) e tira cada
  linha como uma senoide: mediana de 1,5 s da amplitude lenta (um filtro passa-faixa estreito "tocava"
  antes de cada batida). 24 harmônicos, 4 min estéreo: 1,7 s
- [x] Knobs RUÍDO (0–30 dB, padrão 15), RANGIDO (0–24 dB, padrão 12), ZUMBIDO (0–30 dB, padrão 24);
  testes com um violão sintético de partes conhecidas (`tests/guitar_take.py`)

Medido (violão sintético: Mi menor e Lá menor com cauda, rangido entre os acordes, chiado -55 dB e
zumbido de 60 Hz), knobs padrão: silêncio antes de tocar -58 → -89 dB; corpo e cauda dos acordes iguais
(0,0 dB); rangido -12 dB; ataque da batida igual. 4 min estéreo em ~10 s (a voz leva ~4 s na mesma
máquina hoje). Gravação real (a voz do M6, 109 s): não acha zumbido falso, nível igual.
Sem gravação real de violão para testar ainda: falta o teste de ouvido.

**Aceite:** numa gravação de violão com chiado e rangidos, o fundo some nas pausas e os rangidos
baixam sem o violão perder brilho nem cauda.

---

## M8 — Separador de stems (MVP: voz × violão/guitarra)
**Objetivo:** clique direito num clip → "Separar voz e instrumento" → duas tracks novas.

- [x] Clique direito num clip → "Separar voz e instrumento...". Sem o `audio-separator` instalado, o
  menu explica como instalar (`pip install -e ".[stems]"`, que agora inclui `audioread`: o pacote o
  importa mas não o declara)
- [x] `stems/worker.py` roda em **processo separado** (`QProcess` chamando `python -m dawvas.stems.worker`),
  em prioridade baixa; progresso por linhas no stdout
- [x] Modelo: testados no `test_files/Hey.m4a` (voz + violão, um microfone só) os MDX-Net
  `UVR-MDX-NET-Voc_FT` e `Kim_Vocal_2` (o `Main_406` é "VIP", só para assinantes do UVR: descartado).
  Separavam bem onde só o violão toca, mas **deixavam o violão na voz enquanto se canta**.
  **Escolhido no ouvido pelo usuário: `vocals_mel_band_roformer`** (Mel-Band Roformer, torch na CPU):
  separa de verdade, mas é ~3x mais lento que o MDX e o modelo tem 913 MB. (Muda a regra antiga
  "evitar Roformer na V1", a pedido.)
- [x] Download do modelo na primeira vez, com aviso de tamanho e tempo; guardado em `~/.dawvas/models/`
- [x] Barra de progresso não bloqueante na barra de status, com botão Cancelar
- [x] Núcleos: **2 threads enquanto o transporte toca, todos menos 2 quando parado** (o app avisa o
  worker por stdin; o torch troca entre camadas da rede). Medido com `bench_engine.py` (8 tracks,
  3 pedais, bloco 1024) com o notebook na tomada, separando ao mesmo tempo: sem separar 21 %; 2 threads
  23 % (máx. 57 %); 4 threads 27 % mas picos de 220 % (estalos); 10 threads 111 %. Na bateria tudo
  fica ~4x mais lento (a CPU é limitada): medir sempre na tomada
- [x] Resultado: duas tracks novas, "Voz" e "Violão/Guitarra", logo abaixo, no tempo exato do clip
  (mesmo ganho e fades), a track original silenciada; um passo de desfazer. A voz vem do modelo e o
  instrumento é **original − voz**: as duas somadas dão exatamente o original
- [x] Mesmo padrão do `CleanPool` (segundo plano, cache por conteúdo, progresso), mas em processo
  separado; nas tracks novas dá para pôr LIMPA VOZ / LIMPA VIOLÃO
- [x] Resultado guardado em `~/.dawvas/stems/<chave>/` (FLAC 24 bits; chave = conteúdo da fonte +
  trecho + modelo): separar o mesmo trecho de novo é instantâneo. Fica fora do cache de propósito:
  o projeto aponta para esses arquivos
- [x] Medir e anotar aqui quanto tempo leva uma música de 3 min no notebook alvo: **~16 min**
  (i5-1235U na tomada: `Hey.m4a`, 2:44, em 15 min, com 30 s dele "tocando"; carregar o modelo 11 s).
  Memória do worker: ~3 GB no pico. Durante a separação, com o transporte tocando: `bench_engine.py`
  média 28 %, p99 55 %, máx. 76 % (sem estalos). As duas tracks somadas = original (-117 dB);
  onde só o violão toca, a voz fica 46 dB abaixo
- [x] **Clique na voz separada** (achado pelo usuário no `Polly kurt.m4a`, em 33 s): o modelo roda em
  pedaços de 11 s e o arquivo dele pede `num_overlap: 1`, então o pacote os colava ponta com ponta,
  duas "opiniões" diferentes da voz emendadas numa amostra (saltos de 15–79x o nível local em 22, 33
  e 44 s). Agora os pedaços se sobrepõem 2 s e passam um para o outro com janela de Hann (que vai a 0
  nas pontas): 3–5x (normal) nos mesmos pontos, 1 pedaço a mais a cada ~50 s (não os 8x de custo
  da sobreposição do próprio pacote). `VERSION` da chave subiu: as separações antigas são refeitas.
  Separar de novo o mesmo trecho reaproveita o resultado e agora avisa isso na barra de status

**Aceite:** separar uma gravação de voz e violão de 3 min sem travar a interface; as duas tracks somadas soam próximas do original.

---

## M9 — Pedais de verdade (no lugar do amp)
**Objetivo:** pedais que soem bem em violão e voz, inspirados em pedais conhecidos (nomes próprios,
em português; no código, "estilo X").

> O amp saiu da V1, a pedido (foi para "Depois da V1"). Sem amp, o usuário usa por enquanto só
> violão e voz, então a ordem é: reverb, delay, compressor, drive. Sem pedal de gabinete por ora
> (deixaria o violão com som de caixinha; volta se entrar guitarra elétrica).

- [x] **EQ 8** (equalizador de 8 bandas estilo EQ Eight), pedido antes dos outros pedais: pedal largo
  com a curva desenhada e uma bolinha numerada por banda (arrastar = frequência/ganho, roda = Q,
  2 cliques = liga/desliga, botão direito = tipo; quadradinhos 1–8 ligam/desligam). Tipos: corta-graves
  48/12 dB, prateleira grave, sino, rejeita (notch), prateleira aguda, corta-agudos 12/48 dB; ganho
  ±15 dB, Q 0,1–18 (prateleiras até 2 e cortes 12 dB até 4: acima disso ressoam +25–38 dB).
  `fx/eq.py`: biquads do Audio EQ Cookbook, todas as bandas num `sosfilt` com estado; banda plana ou
  desligada não custa nada; arrastando, os coeficientes andam a cada 64 amostras (sem zipper; 128 já
  dava); ligar/desligar ou trocar o tipo tocando faz crossfade (não estala). A curva desenhada é a que
  se ouve (teste). Custo: parado ~0,1 ms por bloco com 8 bandas (1,5x um `sosfilt` puro), arrastando
  ~0,9 ms; 8 tracks com EQ ativo + delay + reverb: o EQ soma ~8% do bloco
- [x] **AFINADOR** (afinador de voz estilo ReaTune/Auto-Tune), pedido logo depois do EQ. Exceção
  aprovada ao "sem pitch-shift na V1": só este afinador de voz (pitch-shift de clips continua fora).
  Pedal offline como os limpadores (processa em segundo plano, cache em disco, custo zero tocando).
  **Refeito por nota** depois do primeiro teste (que decidia quadro a quadro e "tremia": no
  `Paul.m4a`, 73 trocas de nota desfeitas em menos de 150 ms em 32 s, a voz entre dois semitons):
  `clean/pitch.py` (YIN a 16 kHz, quadros de 5 ms; ~1 cent de erro; sabe o que é respiração,
  consoante e silêncio e não mexe), `clean/notes.py` (corta a curva em notas com um Viterbi que
  cobra para trocar de nota: vibrato e oscilação ficam dentro da nota; cada nota tem UM alvo e UM
  deslocamento do começo ao fim: vibrato, "scoop" e
  deslizes do cantor ficam iguais; notas curtas de passagem só acompanham. O alvo: a nota cantada a
  menos de 25 cents de um semitom vai para ele, mesmo fora da escala (blue note, cromatismo: o G
  natural do Day Tripper em Mi maior); só a nota cantada entre dois semitons vai para a da escala), `clean/shift.py`
  (Rubber Band do `pedalboard`, mantém os formantes: cada nota com UM deslocamento fixo, renderizada
  com contexto; entre uma nota e a próxima o deslocamento desliza em 100 ms, em degraus fixos de no
  máximo 20 cents com crossfade (no `Polly kurt` saltava em média 44 cents em 40 ms no meio das
  frases: soava artificial); o trecho sem correção fica o original, bit a bit; deslocamentos numa
  grade de 2,5 cents, e os trechos de mesmo valor vão numa chamada só (cada chamada custa 50–100 ms);
  cache por trecho em memória. Nunca a curva de altura variável do `pedalboard`: ela estalava a
  cada mudança e voltava até 24 ms atrasada).
  Knobs: TOM, CORREÇÃO (o "dry/wet": quanto do caminho até a nota), TOLERÂNCIA (notas a menos de
  tantos cents ficam como estão) + tecla escala (maior, menor, cromática).
  **Editor de notas** estilo ReaTune (`ui/tuner_editor.py`, `ui/tuner_view.py`): abre ao pôr o
  afinador e com 2 cliques no pedal; mostra o que foi cantado (cinza), o que vai soar (azul) e cada
  nota num bloco (verde = fica, laranja = movida, contorno = não mexe). Arrastar uma nota escolhe a
  nota dela; 2 cliques = não corrigir; botão direito = automático. Tudo vira comando (desfazer,
  salvar). **Detectar tom** (`clean/key.py`, `ui/tuning.py`): ao pôr o afinador (e no botão direito
  e no editor), acha o tom pela voz somada às notas das outras faixas (perfis de Krumhansl; no
  `Hey.m4a` a certeza subiu de 0,65 para 0,73) e a afinação da banda pelas outras faixas (o `Hey.m4a`
  está 11 cents abaixo de Lá 440); abaixo de 0,6 de certeza avisa "pouca certeza: confira o tom" (o
  `Polly kurt` dá Lá menor 0,54: a voz quase não canta Fá nem Fá#, a única diferença para Mi menor);
  um passo de desfazer. A faixa pode ter LIMPA VOZ e
  depois o AFINADOR: a limpeza fica em cache e mexer no afinador não limpa de novo. Medido no
  `Paul 1.m4a` (Mi maior, 100%): notas sustentadas 23,6 → 2,9 cents fora em média (90% dentro de
  57 → 8), movimento dentro da nota igual (24,2 → 24,1 cents), o deslocamento varia 0,6 cent
  dentro da nota (não treme); 5 notas claramente fora da escala mantidas; 0 estalos (eram 9);
  ~11 s por 33 s na bateria
- [x] Aceite do usuário no ouvido (afinador por nota: `Paul 1.m4a` em Mi maior a 100% e a 50%, e o editor; sem estalos)
- [ ] Aceite do usuário no ouvido (`Polly kurt.m4a`: voz separada sem o clique; afinador em Mi menor
  deslizando entre as notas, a 100% e a 50%)
- [x] **CÁLICE** (reverb estilo Holy Grail), no lugar do Freeverb do `pedalboard` (metálico, granulado):
  knob REVERB (quantidade), DURAÇÃO (0,6–8 s, tempo para cair 60 dB, medido) e TOM (o quanto a cauda
  escurece); tecla tipo: **salão** e **placa** (`fx/fdn.py`: 8 linhas de atraso com mistura ortogonal,
  difusores na entrada, filtro no laço: a cauda escurece com o tempo) e **mola** (`fx/spring.py`: duas
  molas, cadeia de allpass dispersiva no laço, o "boing"). Trocar o tipo tocando não estala.
  Custo por bloco de 1024: salão ~8x o Freeverb, mola ~4x (na tomada, ~0,4 ms: cabe no orçamento)
- [ ] Aceite do usuário no ouvido (demos de violão e voz do `Hey.m4a`)
- [x] Bench oficial na tomada com o CÁLICE (drive, delay, reverb em 8 tracks): média 41% (era 21% com o
  Freeverb), p99 77%, pico 105%; dentro dos 50%, mas apertado (máquina oscilando ±10 pontos entre rodadas)
- [x] **BATERIA inferida do violão** (pedida depois do protótipo no `Rythm.m4a`, que o usuário aprovou no
  ouvido; exceção aprovada a "instrumentos só depois da V1": sem MIDI, a bateria vira áudio). Clique direito
  num clipe de violão → "Criar bateria (segue o violão)" → quatro faixas novas logo abaixo (Bumbo, Caixa,
  Chimbal, Prato), uma por peça para mixar; o violão continua tocando; um passo de desfazer.
  `drums/onsets.py` (força dos ataques em 64 bandas log, andamento pela autocorrelação com preferência por
  ~120 BPM, rastreador de tempos por programação dinâmica que segue o andamento que oscila: tocado sem
  clique), `drums/grid.py` (cada tempo puxado para o começo do ataque da batida: o pico vem ~20 ms depois
  e o bumbo soava atrasado; o "1" é onde o acorde troca; onde o violão para, a bateria para),
  `drums/kit.py` (bumbo no 1 e 3, caixa no 2 e 4, chimbal em colcheias, prato no primeiro "1" de cada
  trecho; sons sintetizados, sem samples, 3 dB abaixo do protótipo para violão + bateria não passarem de
  0 dB). Em numpy/scipy (o librosa do protótipo só vem com `[stems]`). Correções no submenu "Bateria" do
  clipe: metade do tempo, dobro do tempo, deslocar o "1"; refaz só a síntese, a partir da grade guardada
  (`~/.dawvas/drums/<chave>/grade.json`, uma pasta por variante). Medido no `Rythm.m4a` (101 s): 138 BPM
  oscilando 134–142; tempos a 5 ms (mediana) dos do protótipo, o mesmo "1" em 98% dos compassos; criar
  ~3 s, corrigir ~2 s. Violão sintético com o andamento indo de 116 a 128 BPM e dois compassos de pausa:
  tempos a no máximo 9 ms, "1" certo em todos os compassos, sem bateria na pausa
- [x] Aceite do usuário no ouvido (bateria criada no app, e as correções de tempo e de "1"): aprovado
  em 10/12/2026 como protótipo (samples e mais ritmos ficam para depois)
- [x] **ECO DIGITAL** (delay estilo DD-5), no lugar do Delay (mesmo `kind`, os projetos antigos abrem):
  E.LEVEL, F.BACK, D.TIME e MODO (normal / modulado: ±1,2 ms a 0,7 Hz nas repetições, ~9 cents de
  chorus; trocar de modo tocando desliza). Cada repetição passa de novo por um passa-baixas de 6,5 kHz:
  escurece ao sumir (3 voltas: o grave cai 0,64x, o agudo de 8 kHz cai mais que o dobro disso). A tecla
  sync com o BPM continua. Sem as faixas de tempo do DD-5 (o D.TIME de 40 ms a 1,5 s num knob log já
  cobre) e sem "hold" (precisa de um pé tocando ao vivo; sem automação congelaria silêncio).
  Pedal de 4 knobs: a largura do pedal agora acompanha os knobs e o rótulo mais largo
- [x] **ESPREMEDOR** (compressor estilo Dyna Comp, `fx/compressor.py`, `pedalboard.Compressor`):
  COMPRESSÃO (limiar 0 a -36 dB, 4:1, e devolve ~40% do que tira: girar iguala a dinâmica em vez de só
  baixar), ATAQUE (1–50 ms: lento deixa passar a palhetada), VOLUME (±12 dB); release 150 ms. Medido:
  forte e fraco a 20 dB de distância → menos de 8 dB. Girando um knob, os ajustes andam a cada 64 amostras
  (sem degrau). Achado: o `pedalboard` se "prepara" de novo, esquecendo o envelope, a cada bloco maior que
  o maior anterior (misturar 64 e 1024 estalava): preparado uma vez para 32768 amostras na criação, e
  `reset()` limpa sem desfazer isso. Canais não ligados (num estéreo de verdade cada lado comprime
  sozinho; voz e violão são mono)
- [x] **MÉDICO & MONSTRO** (drive estilo Jekyll & Hyde, `fx/twin_drive.py`, `ui/pedals/twin.py`):
  pedal largo em duas metades (médico de jaleco branco, monstro roxo), um LED e um footswitch por lado
  (cada clique = um passo de desfazer), os dois ligados = em série. MÉDICO estilo Tube Screamer
  (DRIVE, TOM, VOLUME): o violão passa limpo e só os médios com ganho são clipados e somados
  (`x + clip(ganho · passa-altas 720 Hz)`): no drive 0,3 o Mi grave sai limpo (3º harmônico 0,1%) e
  o 1 kHz já distorce (7%). MONSTRO (DRIVE, GRAVE, AGUDO, VOLUME): passa-altas de 100 Hz, até 54 dB
  de ganho, clip mais duro (`x/(1+x⁴)^¼`), passa-baixas de 6,5 kHz contra o chiado e prateleiras de
  ±12 dB em 120 Hz e 2,5 kHz. Clipping com **oversampling 4x** (`fx/oversample.py`, elípticos com
  estado): num Mi4 no MONSTRO no máximo o aliasing cai de -44 para -68 dB. Um take mono (os dois canais
  iguais) é processado uma vez só e copiado: exatamente o mesmo resultado (teste), metade do custo.
  O Drive simples continua (é o mais barato)
- [x] Custo por bloco de 1024, medido intercalado (todos sob a mesma carga), relativo ao CÁLICE:
  ECO DIGITAL 0,5x (igual ao Drive), ESPREMEDOR 0,1x, MÉDICO & MONSTRO 1x com um lado e 2x com os dois
  (num take mono). O bench oficial não deu números estáveis nesta sessão (69% e 130% em duas rodadas
  iguais, com a máquina ocupada; os "1,3 GHz" que o Windows mostrava eram só a frequência base, não
  uma trava): ver a revisão de performance do M10
- [ ] Aceite do usuário no ouvido (ECO DIGITAL normal e modulado, ESPREMEDOR num violão dedilhado,
  MÉDICO, MONSTRO e os dois juntos num violão)
---

## M10 — Polimento e entrega da V1
- [x] **Freeze de track**: renderiza a track com efeitos para o cache e toca o arquivo (desliga a cadeia); "Unfreeze" volta
  - menu Track → "Congelar track (renderiza os pedais)" / "Descongelar track"; um passo de desfazer cada.
    Render antes do fader (volume, pan, mute e solo continuam valendo) num WAV float32 em
    `~/.dawvas/frozen/` (fora do cache: o projeto aponta para ele; passa de 0 dB sem cortar), até a cauda ficar abaixo de -100 dB por 0,5 s
    (no máximo 30 s de cauda). Os clips e os pedais originais ficam guardados na track (e no `.dawvas`).
    Teste: a mixagem congelada é igual à de antes (diferença < 1e-5). Se a track muda durante o render,
    o resultado é descartado; com um limpador ainda processando, pede para esperar
- [x] Metrônomo (clique gerado, volume próprio, acento no 1º tempo)
  - `K` ou o botão na barra de transporte; volume ao lado (-30 a 0 dB); fica salvo nas preferências
    (não é do projeto, não entra no desfazer). Segue o BPM e o compasso do projeto, a partir do 0.
    Só na saída ao vivo: nunca no export (`audio/metronome.py`: dois cliques gerados uma vez, o
    callback só soma pedaços deles). Com ele ligado, o play não para no fim do projeto
- [x] Marcadores na régua (`;` adiciona; clique vai até ele)
  - bandeirinhas azuis numeradas; botão direito → remover; desfazível e salvo no `.dawvas`
- [x] Menu de contexto do clip: Normalizar, Inverter (reverse), Renomear, Cor
  - Normalizar: o pico do que o clip toca (a cópia limpa, se houver) vai a -1 dB, cada clip sozinho
    (no máximo +24 dB). Inverter: o trecho do clip, de trás para frente, vira um WAV float em
    `~/.dawvas/reversed/` e o clip passa a apontar para ele (o original nunca é reescrito; inverter de
    novo volta ao nome original). Cor: 7 cores claras do Paint (amarelo continua = selecionado).
    Nome e cor passam para os pedaços ao cortar e ficam no projeto
- [x] Tela "Atalhos" (`F1`) gerada a partir de `ui/shortcuts.py`
  - `shortcuts.SHEET` (teclado + mouse); um teste confere que todo atalho do arquivo está na lista
- [x] Revisão de performance com `bench_engine.py` e `--debug` no notebook alvo; registrar resultados aqui
  - Achado: o `scipy.signal.sosfilt` gasta ~40 µs por chamada só checando e remodelando (mais que a
    própria filtragem num bloco de 1024). `fx/filters.py` chama o núcleo do scipy direto (resultado
    idêntico; volta ao público se o scipy mudar) e Drive, ECO DIGITAL, MÉDICO & MONSTRO, a mola e o
    oversampling passam por ele. Bench (8 tracks, drive + delay + reverb, bloco 1024), intercalado:
    **22,6% → 17,2%** de média. Drive ~10x mais barato; MÉDICO & MONSTRO ~2x. Girar o TOM do Drive
    recalculava um Butterworth por bloco (0,4 ms): agora a fórmula equivalente do EQ (bit a bit, 7x
    mais barata). De quebra: o caminho mono do MÉDICO & MONSTRO deixava o estado do canal direito
    parado (um mono seguido de um estéreo começaria com um degrau na direita): corrigido, com teste
  - Custo por bloco de 1024 (estéreo, mediana, CPU ~2,5 GHz): EQ 0,02 ms, ESPREMEDOR 0,03, Drive 0,04,
    ECO DIGITAL 0,10, MÉDICO & MONSTRO 0,19 (0,11 num take mono), CÁLICE salão 0,24, limitador 0,02
  - No app de verdade (WASAPI, 8 tracks × drive/delay/reverb, 12 s cada, callback cronometrado):
    só tocando média 26% (p99 86%); girando um knob a cada 50 ms 30% (p99 110%); zoom a cada 100 ms
    30% (p99 127%); **0 xruns** em todos. O app fica acima do bench (17%) porque tocando em tempo real
    a CPU não sobe o clock como no bench (que roda sem parar) e a UI disputa o GIL; os picos acima de
    100% são essa disputa, e o buffer do WASAPI os absorve
  - Parado (janela aberta, saída de áudio ligada, 10 s): **0,2% da máquina** (2,8% de um núcleo); limite 3%
  - Abrir um projeto de 10 faixas de 4 min (FLAC estéreo) até todas as waveforms prontas: com o cache
    pronto **0,55 s** (0,12 s na segunda vez, com o disco quente); limite 3 s. Sem cache (decodificando
    tudo): 4,6 s, sem travar a janela
- [x] Build com PyInstaller (pasta única) + ícone desenhado no Paint
  - `pip install -e ".[build]"` e `python scripts/build.py` → `dist/Dawvas/Dawvas.exe` (354 MB, sem
    console). Ícone: `scripts/make_icon.py` desenha um pedalzinho laranja com os traços tremidos do app
    (`assets/icon.png` e `.ico`). Testado o .exe numa pasta de usuário vazia: abre um projeto e decodifica
    um `.m4a` pelo ffmpeg embutido. O separador de stems fica fora (torch + modelo = vários GB): no .exe
    o menu explica que ele só funciona rodando pelo Python com `.[stems]`
- [x] README com instalação, uso e capturas de tela
  - `README.md` (o que faz, instalar, stems, versão empacotada, usar, onde ficam os arquivos, licença)
    com uma captura da janela em `docs/img/dawvas.png`

**Aceite da V1:** gravar a ideia de uma música inteira (importar, cortar, arrumar, pedais, limpeza, stems, exportar) sem abrir o terminal.
✅ Aceito pelo usuário em 10/12/2026 ("está ótimo para uma V1, não vejo o que polir"), pedindo só o M11.

---

## M11 — Linux, macOS e instaladores (fecha a V1: versão 1.0.0)
**Objetivo:** um instalador e um executável para cada sistema, abrindo sem terminal.

- [x] Código: o que era do Windows já tinha alternativa (WASAPI só no Windows, `nice` no worker de stems
  fora dele, ffmpeg sem janela só no Windows). No macOS, abrir um `.dawvas` com dois cliques chega
  como evento (`FileOpen`), não como argumento: `app.FileOpener` (teste). No Linux, `setDesktopFileName`
  liga a janela ao `dawvas.desktop` (ícone na dock)
- [x] Linux testado no WSL (Ubuntu 26.04, Python 3.12): **286 testes passam** (2 pulados: stems sem o
  extra). App empacotado rodando num ambiente limpo (sem PortAudio nem ALSA no sistema): janela em 1,4 s,
  decodifica `.m4a` pelo ffmpeg embutido, abre a saída de áudio
- [x] `scripts/build.py` para os três sistemas (`--no-installer` para só o app), com `pack_windows.py`,
  `pack_macos.py`, `pack_linux.py` e os modelos em `scripts/installer/`:
  - Windows: `Dawvas.exe` sem console + instalador Inno Setup (`Dawvas-<v>-windows-setup.exe`): por
    usuário, sem admin, menu Iniciar, ícone opcional na área de trabalho, `.dawvas` abre no Dawvas,
    desinstalador, em português
  - macOS: `Dawvas.app` (versão, Retina, tipo de documento `.dawvas`, assinado ad hoc de novo depois
    de editar o Info.plist) dentro de `Dawvas-<v>-macos.dmg` com atalho para Aplicativos. Sem Developer
    ID (conta paga): na primeira vez, botão direito → Abrir
  - Linux: `dawvas_<v>_amd64.deb` (em /opt/dawvas, `dawvas` no PATH, menu, ícone, tipo MIME
    `application/x-dawvas`) e `Dawvas-<v>-x86_64.AppImage`. Os dois levam o próprio PortAudio (o
    `sounddevice` procura o do sistema: `scripts/dawvas_entry.py` aponta para o embutido)
- [x] GitHub Actions: `tests.yml` (lint + testes nos três sistemas a cada push) e `build.yml` (numa tag
  `v*`: os quatro arquivos, publicados em Releases; Linux montado no Ubuntu 22.04 para rodar dele em diante)
- [x] `LICENSE` (GPLv3, obrigatório ao distribuir por causa do `pedalboard`), versão 1.0.0, README com
  a instalação de cada sistema
- [x] Primeira rodada do `build.yml` no GitHub (10/12/2026, tag `v1.0.0`): os quatro arquivos saíram
  e estão em https://github.com/pedrodatasci/Dawvas/releases/tag/v1.0.0 (`.dmg` 90 MB, instalador do
  Windows 90 MB, AppImage 179 MB, `.deb` 151 MB). Os testes passam nos três sistemas no CI. Ainda não
  abertos num Mac de verdade, nem o instalador do Windows e o AppImage instalados por alguém.
  A 1ª rodada achou duas disputas de cache (dois arquivos de mesmo conteúdo decodificando juntos), corrigidas

---

## V1.1 — Faixas e versão portátil
**Objetivo:** mexer nas faixas inteiras, não só nos clips; um jeito de rodar no Windows sem instalar.

- [x] Nova faixa vazia (`Ctrl+T`, abaixo da selecionada; nome livre "Faixa N"), duplicar faixa
  (`Ctrl+Shift+D`: clips apontando para os mesmos arquivos, pedais copiados com estado próprio, volume,
  pan, mute/solo e a faixa congelada; soa idêntica à original, teste), renomear (`F2`), mover
  (`Alt+↑/↓` ou arrastar o cabeçalho) e apagar (`Ctrl+Delete`; desfazer traz a mesma faixa de volta,
  com pedais e tudo). Menu Track e botão direito no cabeçalho; um passo de desfazer cada.
  `model/tracks.py`, `ui/tracks.py`; testes em `tests/test_tracks.py`
- [x] Zip portátil do Windows (`Dawvas-windows-portatil.zip`, nome sem versão: o link para a última
  release nunca muda) com um `LEIA-ME.txt`; testado extraindo com o Windows e abrindo num perfil vazio
- [x] README refeito: todos os recursos, como usar cada um, capturas novas em `docs/img/`

---

## Ideias leves que cabem na V1 (se sobrar tempo)
- [ ] **Afinador** de guitarra (detecção de pitch por autocorrelação/YIN na entrada) com ponteiro tosco
- [ ] **Gravação** de 1 entrada (mic/interface) numa track, sem monitorar pelo amp; aplica o amp depois, no playback
- [ ] Tap tempo (clicar no ritmo para definir o BPM)
- [ ] Lista de arquivos recentes e "abrir último projeto" ao iniciar
- [ ] Contagem antes do play (1 compasso de metrônomo)
- [ ] Pedal **Tremolo** (LFO de volume, muito barato) e **Chorus** (`pedalboard.Chorus`) reaproveitando o `PedalWidget`
- [ ] Botão "modo tosco extra" que aumenta a tremida do traço (pura diversão)

## Depois da V1 (não fazer agora)
- Amp "BOX-30" (estilo AC30) com posição de microfone, e pedal de gabinete (para guitarra elétrica)
- Monitoração ao vivo pelo amp com baixa latência (provável motor em processo separado + memória compartilhada)
- Automação de parâmetros
- Hospedar VST3 (`pedalboard.load_plugin`)
- MIDI e instrumentos
- Time-stretch / pitch-shift de clips (o AFINADOR de voz é a única exceção na V1)
- Stem split em 4 partes (bateria, baixo, outros)
- Redimensionar altura de track, grupos, sends/returns

---

## Riscos conhecidos e o que fazer
| Risco | Sintoma | Saída |
|---|---|---|
| GIL: pintura pesada da UI atrasa o callback | estalos ao dar zoom/scroll | baixar custo do `paintEvent`, subir o buffer para 2048; em último caso, motor em processo separado |
| CPU alta com amp + vários pedais | xruns no `--debug` | Freeze de track; oversampling só no export |
| Instalação do stem split pesada (onnxruntime e possivelmente PyTorch) | `pip` demorado, vários GB | manter como extra opcional `[stems]` |
| Latência alta no Windows (driver MME) | atraso entre play e som | preferir WASAPI; permitir escolher host API nas preferências |
| Aliasing no Drive/amp | agudos ásperos e metálicos | filtro de tom antes do waveshaper; oversampling 2x no export |
