#!/usr/bin/env python3
"""Regenerate the approved R7.6 Figure 1 from the archived R7.5 SVG.
Usage: python3 render_figure1_R7_6.py /path/to/NEW_OUTPUT_DIRECTORY
Needs Python lxml, pymupdf, Pillow and inkscape executable; Liberation Sans fonts.
Never overwrites the signed archive. Rendering metadata can differ across versions."""
import subprocess,sys
from pathlib import Path
import fitz
from PIL import Image
here=Path(__file__).resolve().parent
base=here.parent
dest=Path(sys.argv[1]).expanduser().resolve()
dest.mkdir(parents=True,exist_ok=False)
svg=dest/'Figure1.svg';png=dest/'Figure1.png';pdf=dest/'Figure1.pdf'
subprocess.run([sys.executable,str(here/'revise_figure1_tree_R7_6.py'),str(base/'HISTORY/FIGURE1_R7_5_BEFORE_TREE/Figure1.svg'),str(svg)],check=True)
subprocess.run(['inkscape',str(svg),'--export-type=png','--export-width=3840',f'--export-filename={png}'],check=True)
subprocess.run(['inkscape',str(svg),'--export-type=pdf',f'--export-filename={pdf}'],check=True)
with fitz.open(pdf) as doc:
 pix=doc[0].get_pixmap(dpi=600,alpha=False)
 Image.frombytes('RGB',(pix.width,pix.height),pix.samples).save(dest/'Figure1.tiff',dpi=(600,600),compression='tiff_lzw')
print(dest)
