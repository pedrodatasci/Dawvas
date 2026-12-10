# Dawvas

Uma DAW simples, feita do zero em Python, que roda liso num notebook modesto (i5, 16 GB, sem placa
de vídeo). O visual é tosco de propósito, como se tivesse sido desenhado no Paint: a CPU fica para o
áudio, não para a interface.

![Dawvas: duas faixas, marcadores na régua e os pedais do violão](docs/img/dawvas.png)

## O que dá para fazer

- **Importar** quase qualquer áudio ou vídeo (wav, mp3, flac, ogg, m4a, aac, opus, mp4, mov, mkv...):
  arraste da pasta para a timeline ou use `Ctrl+I`.
- **Editar sem estragar o original**: cortar no playhead (`Ctrl+E`), duplicar, apagar, aparar as
  bordas, fades, ganho, grade e snap, loop. Tudo pode ser desfeito.
- **Menu do clip** (botão direito): Normalizar, Inverter, Renomear e Cor.
- **Pedais por faixa** (até 6), desenhados como pedais de chão:
  - EQ 8 (equalizador de 8 bandas)
  - ESPREMEDOR (compressor)
  - Drive e MÉDICO & MONSTRO (dois drives num pedal só)
  - ECO DIGITAL (delay)
  - CÁLICE (reverb de salão, placa e mola)
- **Limpeza** em segundo plano: LIMPA VOZ tira ruído de fundo, respiração e "s" estridente;
  LIMPA VIOLÃO tira chiado, rangido de dedo e zumbido.
- **AFINADOR de voz**: puxa cada nota para o tom da música. Tem um editor de notas para corrigir na mão.
- **Separar voz e instrumento** de uma gravação (opcional, veja abaixo).
- **Criar bateria** que segue um violão tocado sem clique: bumbo, caixa, chimbal e prato, cada um
  numa faixa.
- **Metrônomo** (`K`) e **marcadores** na régua (`;`).
- **Congelar faixa**: grava os pedais num arquivo para economizar CPU.
- **Exportar** (`Ctrl+R`) em WAV 24 bits, FLAC ou MP3: a mixagem inteira, só o loop, ou uma faixa
  por arquivo.

`F1` mostra todos os atalhos.

## Instalar

Os instaladores ficam na página **Releases** do repositório, um para cada sistema. Nenhum precisa
de Python, e o Dawvas abre como um app normal, sem janela de terminal.

| Sistema | Arquivo | Como instalar |
|---|---|---|
| Windows 10/11 (64 bits) | `Dawvas-1.0.0-windows-setup.exe` | Abra e siga o assistente. Não pede senha de administrador; cria o atalho no menu Iniciar e faz os projetos `.dawvas` abrirem no Dawvas |
| macOS em Mac com Apple Silicon (M1 ou mais novo) | `Dawvas-1.0.0-macos.dmg` | Abra e arraste o Dawvas para Aplicativos. Na primeira vez, clique com o botão direito no app → Abrir (ele não é assinado pela Apple) |
| Linux (Ubuntu 22.04+, Debian 12+, Mint 21+) | `dawvas_1.0.0_amd64.deb` | `sudo apt install ./dawvas_1.0.0_amd64.deb`. Aparece no menu de aplicativos |
| Linux (qualquer distribuição de 64 bits de 2022 para cá) | `Dawvas-1.0.0-x86_64.AppImage` | Não instala nada: dê permissão de execução (`chmod +x`) e abra com dois cliques |

O Windows pode mostrar "O Windows protegeu o computador" na primeira vez, porque o instalador não é
assinado. Clique em **Mais informações → Executar assim mesmo**.

A saída de áudio e o tamanho do buffer ficam em **Editar → Preferências**. No Windows o Dawvas
prefere o WASAPI, que tem menos atraso que o driver padrão.

### Rodar pelo Python

Precisa do Python 3.12 ou mais novo. No Linux, instale antes o PortAudio:
`sudo apt install libportaudio2`. Na pasta do projeto:

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows (no Linux/macOS: source .venv/bin/activate)
pip install -e .
python -m dawvas
```

Para abrir um projeto direto: `python -m dawvas minha-musica.dawvas`. Com `--debug` aparece o
medidor de CPU do áudio na barra de status.

### Separador de voz e instrumento (opcional)

Só funciona rodando pelo Python: o torch e o modelo somam vários GB e não cabem nos instaladores.
Na primeira separação ele ainda baixa o modelo, de 913 MB:

```bash
pip install -e ".[stems]"
```

Uma música de 3 minutos leva uns 15 minutos num i5. Dá para continuar usando o app enquanto isso.

### Gerar os instaladores

Cada sistema gera o seu: o PyInstaller não gera um instalador de Windows rodando no Mac, por
exemplo.

```bash
pip install -e ".[build]"
python scripts/build.py
```

O resultado vai para `dist/`. Cada sistema precisa de uma ferramenta a mais:

- **Windows:** o instalador precisa do [Inno Setup 6](https://jrsoftware.org/isdl.php).
- **Linux:** o AppImage precisa do `appimagetool` (indique onde ele está em `APPIMAGETOOL`), e o
  `libportaudio2` tem que estar instalado.
- **macOS:** o `.dmg` sai direto, sem nada a mais.

No GitHub isso é automático:

- **A cada push**, o workflow `tests` roda os testes nos três sistemas.
- **Ao criar uma tag de versão**, o workflow `build` gera os quatro arquivos e publica tudo em
  Releases. Para isso: `git tag v1.0.0 && git push --tags`.

## Usar

1. **Importe** os arquivos: arraste da pasta, ou use `Ctrl+I`. Vários arquivos de uma vez caem um
   por faixa, alinhados.
2. **Arrume** os clips:
   - arraste para mover;
   - puxe as bordas para aparar;
   - use os quadradinhos no topo do clip para fazer fades;
   - use Alt + arrastar para o ganho.
3. **Pedais**: clique no nome da faixa e use "+ pedal" embaixo.
   - Arraste o knob na vertical para girar; Shift deixa o ajuste mais fino; 2 cliques voltam ao
     valor padrão.
   - O footswitch liga e desliga o pedal.
   - Arrastar o pedal muda a ordem; o botão direito remove.
4. **Limpeza e afinador**: entram como pedais (LIMPA VOZ, LIMPA VIOLÃO, AFINADOR).
   - Eles processam o arquivo inteiro em segundo plano. Enquanto isso o LED fica laranja e o som
     antigo continua tocando.
   - Dois cliques no AFINADOR abrem o editor de notas.
5. **Separar e bateria**: clique com o botão direito num clip e escolha "Separar voz e instrumento"
   ou "Criar bateria". As faixas novas aparecem logo abaixo do clip.
6. **Salve** com `Ctrl+S`. O Dawvas também salva sozinho a cada 2 minutos e, se o app fechar de
   repente, oferece recuperar o trabalho.
7. **Exporte** com `Ctrl+R`.

Se o computador não der conta de tantos pedais (aparecem estalos), use **Track → Congelar track**
nas faixas que já estão prontas.

## Onde ficam os arquivos

Tudo o que o Dawvas gera fica em `~/.dawvas/` (no Windows, `C:\Users\<você>\.dawvas\`). Seus
arquivos originais nunca são alterados.

| Pasta | O que tem |
|---|---|
| `cache/` | Áudio decodificado e as limpezas. Pode ser apagada: é refeita quando precisar |
| `stems/`, `drums/`, `frozen/`, `reversed/` | Separações, baterias, faixas congeladas e clips invertidos. Os projetos apontam para esses arquivos: não apague |
| `models/` | O modelo do separador |
| `presets/` | Presets dos pedais |

## Licença

GPLv3. O Dawvas usa o `pedalboard` do Spotify, que é GPLv3. A fonte Comic Neue está sob a licença
OFL (`src/dawvas/assets/fonts/OFL.txt`).
