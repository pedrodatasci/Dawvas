"""Single source of keyboard shortcuts (see the table in CLAUDE.md)."""

NEW = "Ctrl+N"
OPEN = "Ctrl+O"  # project
SAVE = "Ctrl+S"
SAVE_AS = "Ctrl+Shift+S"
IMPORT = "Ctrl+I"  # audio/video files
EXPORT = "Ctrl+R"
QUIT = "Ctrl+Q"
UNDO = "Ctrl+Z"
REDO = "Ctrl+Shift+Z"
PREFERENCES = "Ctrl+,"
PLAY_STOP = "Space"
HOME = "Home"
SPLIT = "Ctrl+E"
DELETE = "Delete"
DUPLICATE = "Ctrl+D"
LOOP = "L"
METRONOME = "K"
MARKER = ";"  # at the playhead
SNAP = "G"
MUTE = "M"  # selected track
SOLO = "S"
NEW_TRACK = "Ctrl+T"  # empty, under the selected track
DUP_TRACK = "Ctrl+Shift+D"
RENAME_TRACK = "F2"
TRACK_UP = "Alt+Up"
TRACK_DOWN = "Alt+Down"
DELETE_TRACK = "Ctrl+Delete"
HELP = "F1"  # this list, on screen

# What the F1 screen shows, in this order (title, then key and action rows).
SHEET: tuple[tuple[str, tuple[tuple[str, str], ...]], ...] = (
    (
        "Transporte",
        (
            (PLAY_STOP, "Tocar / parar"),
            (HOME, "Playhead para o início"),
            (LOOP, "Liga/desliga o loop (arraste na metade de cima da régua)"),
            (METRONOME, "Liga/desliga o metrônomo"),
            (MARKER, "Marcador no playhead (clique nele para voltar)"),
        ),
    ),
    (
        "Edição",
        (
            (SPLIT, "Cortar no playhead (selecionados; sem seleção, todos)"),
            (DUPLICATE, "Duplicar logo depois"),
            (DELETE, "Apagar clips selecionados"),
            (UNDO, "Desfazer"),
            (REDO, "Refazer"),
            (SNAP, "Liga/desliga o snap na grade"),
        ),
    ),
    (
        "Faixas",
        (
            (MUTE, "Mute da faixa selecionada"),
            (SOLO, "Solo da faixa selecionada"),
            (NEW_TRACK, "Nova faixa vazia (abaixo da selecionada)"),
            (DUP_TRACK, "Duplicar a faixa (clips, pedais, volume e pan)"),
            (RENAME_TRACK, "Renomear a faixa"),
            (TRACK_UP, "Mover a faixa para cima"),
            (TRACK_DOWN, "Mover a faixa para baixo"),
            (DELETE_TRACK, "Apagar a faixa (Ctrl+Z traz de volta)"),
        ),
    ),
    (
        "Projeto",
        (
            (NEW, "Novo projeto"),
            (OPEN, "Abrir projeto"),
            (SAVE, "Salvar"),
            (SAVE_AS, "Salvar como"),
            (IMPORT, "Importar áudio ou vídeo"),
            (EXPORT, "Exportar mixagem"),
            (PREFERENCES, "Preferências (saída de áudio, buffer)"),
            (HELP, "Esta lista"),
        ),
    ),
    (
        "Mouse",
        (
            ("Ctrl + roda", "Zoom horizontal"),
            ("Roda / Shift + roda", "Rolar para os lados / para cima e para baixo"),
            ("Alt + arrastar", "Ganho do clip"),
            ("Shift + clique", "Somar à seleção"),
            ("Botão direito", "Menu do clip, do pedal e da faixa (no cabeçalho)"),
            ("Arrastar o cabeçalho", "Muda a faixa de lugar"),
            ("2 cliques no knob", "Volta ao valor padrão (Shift = ajuste fino)"),
        ),
    ),
)
