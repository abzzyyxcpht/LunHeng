"""Illustrated, keyboard-accessible actions in the assistant and settings windows."""
import tkinter as tk
from tkinter import ttk

from . import desktop_widgets as ui


def draw_symbol(canvas, name, ink, accent):
    """Draw compact editorial marks in a 50 by 42 artboard."""
    def line(*points, color=ink, width=2):
        canvas.create_line(*points,fill=color,width=width,capstyle='round',joinstyle='round')
    def box(x,y,w,h):
        canvas.create_rectangle(x,y,x+w,y+h,outline=ink,width=1)
    if name=='sheets':
        box(9,5,23,26)
        box(15,10,24,26)
        for y in (16,20,24):
            line(20,y,32,y,width=1)
        line(24,30,28,32,37,24,color=accent)
    elif name=='book':
        line(4,10,14,8,23,12,23,33,13,29,4,31,4,10)
        line(23,12,32,8,43,10,43,31,32,29,23,33)
        line(30,10,30,22,33,19,36,20,36,9,color=accent,width=2)
    elif name=='search':
        box(5,6,23,27)
        for y in (12,17,22):
            line(9,y,21,y,width=1)
        canvas.create_oval(21,11,39,29,outline=accent,width=3)
        line(36,27,44,35,color=accent,width=3)
    elif name=='branch':
        line(8,21,20,21,28,10,39,10)
        line(20,21,38,21)
        line(20,21,28,32,39,32)
        for x,y in [(8,21),(39,10),(39,21),(39,32)]:
            canvas.create_oval(x-3,y-3,x+3,y+3,fill=accent,outline='')
    elif name=='tune':
        for x,h in ((12,12),(24,27),(36,17)):
            line(x,6,x,35,width=1)
            canvas.create_oval(x-3,h-3,x+3,h+3,fill=accent,outline='')
    else:
        for i in range(3):
            y=9+i*10
            canvas.create_oval(6,y,10,y+4,fill=accent,outline='')
            line(16,y+2,39,y+2,width=2)


def tile(parent, title, detail, symbol, command, fonts, *, color=None):
    color=color or ui.MUTED
    panel=tk.Frame(parent,bg=ui.CARD,highlightthickness=1,highlightbackground=ui.CARD)
    panel.columnconfigure(1,weight=1)
    art=tk.Canvas(panel,width=49,height=42,bg=ui.CARD,bd=0,highlightthickness=0,cursor='hand2')
    art.grid(row=0,column=0,rowspan=2,padx=(8,3),pady=8)
    draw_symbol(art,symbol,ui.INK,color)
    style=ttk.Style(panel)
    key=f'LHTile{ui.CARD[1:]}{fonts(10,bold=True)}.TButton'
    style.configure(key,background=ui.CARD,foreground=ui.INK,font=fonts(10,bold=True),anchor='w',
                    relief='flat',borderwidth=0,padding=(3,1))
    style.map(key,background=[('active',ui.PAPER)],foreground=[('active',color)])
    btn=ttk.Button(panel,text=title,command=command,style=key,cursor='hand2',takefocus=True)
    btn.grid(row=0,column=1,sticky='sw',padx=(2,5),pady=(6,0))
    caption=tk.Label(panel,text=detail,fg=ui.MUTED,bg=ui.CARD,font=fonts(9),anchor='w',cursor='hand2')
    caption.grid(row=1,column=1,sticky='nw',padx=(5,5),pady=(0,7))
    for widget in (panel,art,caption):
        widget.bind('<Button-1>',lambda e:btn.invoke())
    for widget in (panel,art,caption,btn):
        widget.bind('<Enter>',lambda e:panel.configure(highlightbackground=color),add='+')
        widget.bind('<Leave>',lambda e:panel.configure(highlightbackground=ui.RULE),add='+')
    return panel

