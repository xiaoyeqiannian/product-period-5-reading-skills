#!/usr/bin/env python3
"""Create a clearly labelled synthetic parsing example; requires reportlab."""
import sys
from pathlib import Path
from reportlab.pdfgen import canvas


def make(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(path), pagesize=(600,800))
    for pn in range(1,3):
        c.setFont("Helvetica",9)
        c.drawString(50,775,"Synthetic parser example - not a scientific paper")
        c.setFont("Helvetica-Bold",16)
        c.drawString(50,740,f"{pn}. Layout verification")
        c.setFont("Helvetica",10)
        # Intentionally interleaved content stream; geometric y sorting also interleaves.
        for i in range(6):
            c.drawString(50,700-i*17,f"LEFT {i+1}: independent paragraph text")
            c.drawString(325,700-i*17,f"RIGHT {i+1}: different paragraph text")
        c.setFont("Helvetica-Bold",12)
        c.drawString(50,570,"Full-width section: content resumes below in two separate columns")
        c.setFont("Helvetica",10)
        for i in range(4):
            c.drawString(50,540-i*17,f"LOWER LEFT {i+1}: continued reading")
            c.drawString(325,540-i*17,f"LOWER RIGHT {i+1}: continued reading")
        c.drawString(50,440,"Table 1. Synthetic values, not experimental results")
        for y in [420,390,360,330]: c.line(50,y,550,y)
        for x in [50,200,550]: c.line(x,330,x,420)
        c.line(375,330,375,390)
        for x,y,text in [(60,400,"Condition"),(210,400,"Measurements"),(60,370,"A"),
                         (210,370,"12"),(385,370,"768"),(60,340,"B"),(210,340,"24"),(385,340,"1024")]:
            c.drawString(x,y,text)
        c.drawString(50,280,"Equation region:")
        c.drawString(50,250,"E = mc")
        c.setFont("Helvetica",7);c.drawString(81,256,"2")
        c.setFont("Helvetica",10);c.drawString(180,250,"(1)")
        c.setFont("Symbol",10);c.drawString(50,220,"α + β")
        c.setFont("Helvetica",9);c.drawString(50,55,"Footnote: values are artificial and only test extraction.")
        c.drawCentredString(300,25,str(pn));c.showPage()
    c.save()


if __name__=="__main__":
    make(sys.argv[1])
