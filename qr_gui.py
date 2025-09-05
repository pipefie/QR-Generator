import io
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, colorchooser, ttk, messagebox

from PIL import Image, ImageTk
from qr_tool import Style, generate_png  # reuse our logic

def make_preview():
    try:
        payload = content_var.get().strip()
        if not payload:
            raise ValueError("Content is empty")
        style = Style(
            style=style_var.get(),
            fill_color=fill_var.get(),
            back_color=back_var.get(),
            border=int(border_var.get()),
            box_size=int(box_var.get()),
        )
        logo_path = Path(logo_var.get()) if logo_var.get() else None
        # Render to memory buffer
        tmp = Path("_preview.png")
        img_path = generate_png(payload, tmp, ecc=ecc_var.get(), style=style, version=None, logo=logo_path)
        im = Image.open(img_path)
        im = im.resize((300, 300), Image.NEAREST)
        imgtk = ImageTk.PhotoImage(im)
        canvas.config(image=imgtk)
        canvas.image = imgtk
        tmp.unlink(missing_ok=True)
    except Exception as e:
        messagebox.showerror("Error", str(e))

def choose_logo():
    path = filedialog.askopenfilename(title="Choose logo", filetypes=[("Images", "*.png;*.jpg;*.jpeg;*.webp")])
    if path:
        logo_var.set(path)
        make_preview()

def save_as():
    path = filedialog.asksaveasfilename(defaultextension=".png", filetypes=[("PNG", "*.png")])
    if not path:
        return
    try:
        payload = content_var.get().strip()
        style = Style(
            style=style_var.get(),
            fill_color=fill_var.get(),
            back_color=back_var.get(),
            border=int(border_var.get()),
            box_size=int(box_var.get()),
        )
        logo_path = Path(logo_var.get()) if logo_var.get() else None
        generate_png(payload, Path(path), ecc=ecc_var.get(), style=style, version=None, logo=logo_path)
        messagebox.showinfo("Saved", f"Wrote {path}")
    except Exception as e:
        messagebox.showerror("Error", str(e))

root = tk.Tk()
root.title("QR Designer")

content_var = tk.StringVar(value="https://example.com")
style_var = tk.StringVar(value="rounded")
fill_var = tk.StringVar(value="#111827")
back_var = tk.StringVar(value="#ffffff")
ecc_var = tk.StringVar(value="H")
border_var = tk.StringVar(value="4")
box_var = tk.StringVar(value="10")
logo_var = tk.StringVar(value="")

frm = ttk.Frame(root, padding=10)
frm.grid(row=0, column=0, sticky="nsew")
root.columnconfigure(0, weight=1)
root.rowconfigure(0, weight=1)

ttk.Label(frm, text="Content / URL").grid(row=0, column=0, sticky="w")
ttk.Entry(frm, textvariable=content_var, width=48).grid(row=0, column=1, columnspan=3, sticky="ew")

ttk.Label(frm, text="Style").grid(row=1, column=0, sticky="w")
ttk.OptionMenu(frm, style_var, style_var.get(), "square", "rounded", "circle", "gapped").grid(row=1, column=1, sticky="ew")
ttk.Label(frm, text="ECC").grid(row=1, column=2, sticky="e")
ttk.OptionMenu(frm, ecc_var, ecc_var.get(), "L","M","Q","H").grid(row=1, column=3, sticky="ew")

ttk.Label(frm, text="Fill").grid(row=2, column=0, sticky="w")
fill_entry = ttk.Entry(frm, textvariable=fill_var, width=10); fill_entry.grid(row=2, column=1, sticky="w")
ttk.Button(frm, text="Pick", command=lambda: fill_var.set(colorchooser.askcolor(fill_var.get())[1] or fill_var.get())).grid(row=2, column=1, sticky="e")

ttk.Label(frm, text="Background").grid(row=2, column=2, sticky="e")
back_entry = ttk.Entry(frm, textvariable=back_var, width=10); back_entry.grid(row=2, column=3, sticky="w")
ttk.Button(frm, text="Pick", command=lambda: back_var.set(colorchooser.askcolor(back_var.get())[1] or back_var.get())).grid(row=2, column=3, sticky="e")

ttk.Label(frm, text="Border").grid(row=3, column=0, sticky="w")
ttk.Entry(frm, textvariable=border_var, width=6).grid(row=3, column=1, sticky="w")
ttk.Label(frm, text="Box size").grid(row=3, column=2, sticky="e")
ttk.Entry(frm, textvariable=box_var, width=6).grid(row=3, column=3, sticky="w")

ttk.Label(frm, text="Logo").grid(row=4, column=0, sticky="w")
ttk.Entry(frm, textvariable=logo_var, width=30).grid(row=4, column=1, sticky="ew")
ttk.Button(frm, text="Browse", command=choose_logo).grid(row=4, column=2, sticky="w")

ttk.Button(frm, text="Preview", command=make_preview).grid(row=5, column=0, pady=8)
ttk.Button(frm, text="Save…", command=save_as).grid(row=5, column=1, pady=8, sticky="w")

canvas = ttk.Label(frm)
canvas.grid(row=0, column=4, rowspan=6, padx=10)
make_preview()

root.mainloop()
