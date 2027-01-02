#!/bin/sh
# What customers' Hermes and OpenClaw containers may reach: the public internet and nothing else.
# Not this server, its Ollama or other services, not the other servers' private addresses, and no mail ports.
# Safe to run again. It touches only its own chain and the two rules that lead there.
set -eu
NET="${AADHI_HELPERS_NETWORK:-10.231.0.0/16}"
CHAIN=AADHI-HELPERS
ipt() { iptables -w "$@"; }

ipt -N "$CHAIN" 2>/dev/null || true
ipt -F "$CHAIN"
# Answers to the tasks that the helper service hands over.
ipt -A "$CHAIN" -m conntrack --ctstate ESTABLISHED,RELATED -j RETURN
# Everything addressed to this server itself, also by its public address.
ipt -A "$CHAIN" -m addrtype --dst-type LOCAL -j DROP
for private in 0.0.0.0/8 10.0.0.0/8 100.64.0.0/10 127.0.0.0/8 169.254.0.0/16 172.16.0.0/12 192.0.0.0/24 192.168.0.0/16 198.18.0.0/15 224.0.0.0/4 240.0.0.0/4 ${AADHI_HELPERS_ALSO_BLOCK:-}; do
  ipt -A "$CHAIN" -d "$private" -j DROP
done
ipt -A "$CHAIN" -p tcp -m multiport --dports 25,465,587 -j DROP
ipt -A "$CHAIN" -j RETURN
for from in INPUT DOCKER-USER; do
  ipt -C "$from" -s "$NET" -j "$CHAIN" 2>/dev/null || ipt -I "$from" 1 -s "$NET" -j "$CHAIN"
done
