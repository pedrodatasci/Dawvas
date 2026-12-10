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
    ("Tracks", ((MUTE, "Mute da track selecionada"), (SOLO, "Solo da track selecionada"))),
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
            ("Botão direito", "Menu do clip e do pedal"),
            ("2 cliques no knob", "Volta ao valor padrão (Shift = ajuste fino)"),
        ),
    ),
)
