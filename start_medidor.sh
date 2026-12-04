#!/bin/bash
set -e

cd /home/pi/SAMEE200-PANELES/scr

exec /home/pi/medidorsamee200paneles/bin/python \
    /home/pi/SAMEE200-PANELES/scr/pypmedidores.py
