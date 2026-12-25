#!/bin/sh
# Schickt die Sicherung von heute auf den zweiten Server. Läuft täglich nach sichern.py (/etc/cron.d/vergabehelfer).
set -eu
datei=/opt/vergabehelfer/data/sicherungen/helfer-$(date +%F).db
[ -s "$datei" ] || { echo "$(date '+%F %T') FEHLER: Sicherung von heute fehlt"; exit 1; }
if antwort=$(ssh -i /root/.ssh/vergabehelfer-zweitkopie -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=yes \
    -o UserKnownHostsFile=/root/.ssh/vergabehelfer-zweitkopie.host -o ConnectTimeout=20 -T vergabesicherung@194.117.224.100 < "$datei" 2>&1) \
    && [ "$antwort" = "angenommen $(stat -c %s "$datei")" ]; then
  echo "$(date '+%F %T') Zweitkopie $antwort"
else
  echo "$(date '+%F %T') FEHLER: Zweitkopie nicht angenommen: $antwort"; exit 1
fi
