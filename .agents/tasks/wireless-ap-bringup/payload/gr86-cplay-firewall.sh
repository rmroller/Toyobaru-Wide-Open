#!/bin/sh
# GR86: keep the stock CarPlay firewall block (etc/network/ipt_rules.v4 #cplay
# and #dhcp server rules) applied on wlan+, surviving runtime firewall reloads
# applied by tcf_network_manager (libiptc binary blob). Parallels the proven
# gr86-ssh-firewall.sh re-apply loop.
#
# Known limitation, inherited from that pattern: the loop re-adds rules but
# never re-checks chain policy. Verified against the dump's tcf blob
# (etc/sysconfig/libiptc-so_set_replace.blob): the tcf reload sets policy
# itself (:INPUT DROP, :FORWARD DROP, :OUTPUT ACCEPT) and carries no wlan+
# rules, so these ACCEPT rules stay meaningful after a reload. A reload path
# resetting INPUT to ACCEPT would moot the block, but none exists in the dump.
IPT=/usr/sbin/iptables
rule() { $IPT -C "$@" 2>/dev/null || $IPT -A "$@"; }

while true; do
  # cplay rules
  rule INPUT -i wlan+ -p tcp -m multiport --dports 5001,6030,7000 -j ACCEPT
  rule INPUT -i wlan+ -p udp -m multiport --dports 5020,6000,6003,6011,6020,5353 -j ACCEPT
  rule INPUT -i wlan+ -p icmp -j ACCEPT
  rule OUTPUT -o wlan+ -p tcp -m multiport --sports 32768:61000 -j ACCEPT
  rule OUTPUT -o wlan+ -p udp -m multiport --sports 5020,6000,6003,6011,6020,5353 -j ACCEPT
  rule OUTPUT -o wlan+ -p icmp -j ACCEPT
  # dhcp server rules
  rule INPUT -i wlan+ -p udp --dport 67 --sport 68 -j ACCEPT
  rule OUTPUT -o wlan+ -p udp --dport 68 --sport 67 -m state --state ESTABLISHED,RELATED -j ACCEPT
  rule INPUT -i wlan+ -p udp --dport 53 -j ACCEPT
  rule OUTPUT -o wlan+ -p udp --sport 53 -m state --state ESTABLISHED,RELATED -j ACCEPT
  sleep 15
done
