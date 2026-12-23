#!/bin/sh
# One-shot bench check: prove the gr86-cplay-firewall re-apply loop restores
# the CarPlay block after a simulated tcf_network_manager clobber. Evidence
# goes to the serial console for the runner to assert.
export PATH=/bin:/usr/bin:/sbin:/usr/sbin
IPT=/usr/sbin/iptables
say() { echo "$*" > /dev/console; }
fail() { say "firewall bench FAIL: $*"; sync; poweroff -f; exit 1; }

say "firewall bench unit states: firewall=$(systemctl is-active firewall.service 2>&1) tcf_network_manager=$(systemctl is-active tcf_network_manager.service 2>&1) tcf_smartphone_networkmanager=$(systemctl is-active tcf_smartphone_networkmanager.service 2>&1) gr86-cplay-firewall=$(systemctl is-active gr86-cplay-firewall.service 2>&1)"

# The CarPlay block from stock etc/network/ipt_rules.v4, as applied by the
# FEAT-001 payload gr86-cplay-firewall.sh.
RULES='INPUT -i wlan+ -p tcp -m multiport --dports 5001,6030,7000 -j ACCEPT
INPUT -i wlan+ -p udp -m multiport --dports 5020,6000,6003,6011,6020,5353 -j ACCEPT
INPUT -i wlan+ -p icmp -j ACCEPT
OUTPUT -o wlan+ -p tcp -m multiport --sports 32768:61000 -j ACCEPT
OUTPUT -o wlan+ -p udp -m multiport --sports 5020,6000,6003,6011,6020,5353 -j ACCEPT
OUTPUT -o wlan+ -p icmp -j ACCEPT
INPUT -i wlan+ -p udp --dport 67 --sport 68 -j ACCEPT
OUTPUT -o wlan+ -p udp --dport 68 --sport 67 -m state --state ESTABLISHED,RELATED -j ACCEPT
INPUT -i wlan+ -p udp --dport 53 -j ACCEPT
OUTPUT -o wlan+ -p udp --sport 53 -m state --state ESTABLISHED,RELATED -j ACCEPT'

block_present() {
    echo "$RULES" | while IFS= read -r rule; do
        $IPT -C $rule 2>/dev/null || return 1
    done
}

# Settle: the re-apply loop applies the block on its first pass.
sleep 20
block_present || fail "CarPlay block missing after settle"
say "firewall bench verified the CarPlay block is present after settle"
$IPT -S | grep 'wlan+' | while IFS= read -r line; do say "firewall bench rule: $line"; done

# Simulated tcf clobber: remove every instance of the block's rules.
echo "$RULES" | while IFS= read -r rule; do
    while $IPT -D $rule 2>/dev/null; do :; done
done
block_present && fail "CarPlay block still present after deletion"
say "firewall bench deleted the CarPlay block (simulated tcf_network_manager clobber)"

# Re-apply interval is 15 s; allow 20.
sleep 20
block_present || fail "CarPlay block not re-applied within 20 s (re-apply interval 15 s)"
say "firewall bench verified the CarPlay block returned within 20 s of the clobber"
say "GR86_FIREWALL_REAPPLY_VERIFIED"
sync
poweroff -f
