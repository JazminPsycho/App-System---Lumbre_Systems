"""Panel gráfico local. Se inicia manualmente y usa el mismo ejecutor que la CLI."""
import subprocess
import sys
import tempfile

from core.config import ROOT, catalog, configuration
from core.worker import HANDLERS


def rows():
    disabled = configuration().get('disabled', [])
    return [(key, entry['name'], 'desactivado' if key in disabled else entry['status'],
             ', '.join(entry['configuration'].values()),
             key in HANDLERS and key not in disabled)
            for key, entry in catalog().items()]


def main():
    import tkinter as tk
    from tkinter import ttk

    if '62' in configuration().get('disabled', []):
        raise ValueError('Panel desactivado')
    root = tk.Tk(className='Nexus')
    root.title('Nexus · Automatizaciones')
    root.geometry('900x570')
    style = ttk.Style(root)
    style.configure('Treeview', rowheight=25)
    style.configure('Accent.TButton', foreground='#4f2472')
    body = ttk.Frame(root, padding=16)
    body.pack(fill='both', expand=True)
    table = ttk.Treeview(body, columns=('nombre', 'estado', 'config'),
                         selectmode='browse', height=12)
    table.heading('#0', text='ID')
    table.column('#0', width=45, stretch=False)
    for column, title, width in [('nombre', 'Automatización', 340),
                                 ('estado', 'Estado', 190),
                                 ('config', 'Clave de configuración', 170)]:
        table.heading(column, text=title)
        table.column(column, width=width)
    scrollbar = ttk.Scrollbar(body, command=table.yview)
    table.configure(yscrollcommand=scrollbar.set)
    table.grid(row=0, column=0, sticky='nsew')
    scrollbar.grid(row=0, column=1, sticky='ns')
    body.columnconfigure(0, weight=1)
    body.rowconfigure(0, weight=2)
    body.rowconfigure(3, weight=1)
    available = set()
    for key, name, status, settings, enabled in rows():
        table.insert('', 'end', iid=key, text=key, values=(name, status, settings))
        if enabled:
            available.add(key)
    ttk.Label(body, text='Argumentos JSON').grid(row=1, column=0, sticky='w', pady=(12, 0))
    arguments = ttk.Entry(body)
    arguments.insert(0, '{}')
    arguments.grid(row=2, column=0, sticky='ew', pady=(0, 8))
    output = tk.Text(body, height=8, wrap='word', state='disabled')
    output.grid(row=3, column=0, sticky='nsew')
    controls = ttk.Frame(body)
    controls.grid(row=4, column=0, sticky='ew', pady=(10, 0))
    active = None

    def display(message):
        output.configure(state='normal')
        output.delete('1.0', 'end')
        output.insert('1.0', message)
        output.configure(state='disabled')

    def refresh_buttons(*_):
        selected = table.selection()
        launch.configure(state='normal' if active is None and selected
                         and selected[0] in available else 'disabled')
        history.configure(state='normal' if active is None else 'disabled')

    def poll():
        nonlocal active
        process, capture = active
        if process.poll() is None:
            root.after(100, poll)
            return
        capture.seek(0)
        result = capture.read(131_073)
        capture.close()
        active = None
        display(f'Código {process.returncode}\n' + result[:131_072].decode('utf-8', 'replace'))
        refresh_buttons()

    def execute(command, data=None):
        nonlocal active
        if active is not None:
            return
        capture = tempfile.TemporaryFile()
        try:
            process = subprocess.Popen(
                [sys.executable, '-m', 'cli', *command], cwd=ROOT,
                stdin=data if data is not None else subprocess.DEVNULL,
                stdout=capture, stderr=subprocess.STDOUT,
            )
        except OSError:
            capture.close()
            display('No se pudo iniciar Nexus.')
            return
        active = process, capture
        refresh_buttons()
        display('Ejecutando…')
        root.after(100, poll)

    def selected_run():
        selected = table.selection()
        encoded = arguments.get().encode('utf-8')
        if not selected or selected[0] not in available:
            return
        if len(encoded) > 65_536:
            display('La entrada supera el límite.')
            return
        with tempfile.TemporaryFile() as data:
            data.write(encoded)
            data.seek(0)
            execute(['run', selected[0]], data)

    def close():
        if active is None:
            root.destroy()
        else:
            display('Esperá a que termine la ejecución antes de cerrar Nexus.')

    launch = ttk.Button(controls, text='Ejecutar', command=selected_run, style='Accent.TButton')
    launch.pack(side='left')
    history = ttk.Button(controls, text='Historial', command=lambda: execute(['history']))
    history.pack(side='left', padx=8)
    table.bind('<<TreeviewSelect>>', refresh_buttons)
    root.protocol('WM_DELETE_WINDOW', close)
    refresh_buttons()
    root.mainloop()


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print(f'GUI no disponible ({type(error).__name__}). Usá la CLI.', file=sys.stderr)
        raise SystemExit(2)
