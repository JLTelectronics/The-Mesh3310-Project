#!/bin/bash
# genereer gerbers + boorbestanden voor Mesh3310 in productie/gerber
R=$1; B=$R/Kicad_Mesh3310/Mesh3310.kicad_pcb; T=$(mktemp -d -p /tmp/claude-1000/-home-jlt/c82a30e4-7624-4b0e-9b77-2a9733d04494/scratchpad)
kicad-cli pcb export gerbers --board-plot-params -o $T/ $B >/dev/null 2>&1
kicad-cli pcb export drill --format excellon --drill-origin absolute --excellon-zeros-format decimal --excellon-units mm --excellon-separate-th --generate-map --map-format pdf -o $T/ $B >/dev/null 2>&1
for f in $(ls $T | grep -v pdf); do n=$(diff <(grep -v -E 'CreationDate|Created by|date 20|^; DRILL file|GenerationSoftware' $R/productie/gerber/$f) <(grep -v -E 'CreationDate|Created by|date 20|^; DRILL file|GenerationSoftware' $T/$f) | grep -c '^[<>]'); [ $n -gt 0 ] && echo "$f: $n"; done
cp $T/* $R/productie/gerber/; rm -rf $T
