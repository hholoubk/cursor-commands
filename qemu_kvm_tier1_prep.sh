#setup password
echo 'kvmautotest' | passwd --stdin root

yum install -y tmux net-tools


netdev=$(ip -4 route list default | head -1 | grep -Po '(?<=dev )(\S+)')
conid=$(nmcli -g GENERAL.CONNECTION device show ${netdev})
netmac=$(nmcli -g GENERAL.HWADDR device show ${netdev} | sed -e 's/\\//g')
echo $netdev $conid $netmac; sleep 10


nmcli con add type bridge ifname switch con-name switch stp no 802-3-ethernet.cloned-mac-address ${netmac}
nmcli con modify "${conid}" master switch
nmcli con up "${conid}"
sleep 5; ifconfig

cat > /etc/qemu-ifup << 'EOF'
#!/bin/sh
switch=switch
ip link set $1 up
ip link set dev $1 master ${switch}
ip link set ${switch} type bridge forward_delay 0
ip link set ${switch} type bridge stp_state 0
EOF

cat > /etc/qemu-ifdown << 'EOF'
#!/bin/sh
ip link set $1 down
ip link set dev $1 nomaster
EOF

chmod a+rx /etc/qemu-if*


yum  install -y git vim gcc ksm* 
yum install -y libvirt-* libguestfs-* virt-install
yum install -y python3-sphinx gdb* net-tools tcpdump

systemctl enable --now virtqemud.socket;
systemctl enable --now virtnetworkd.socket;
systemctl restart virtnetworkd.socket;
systemctl restart virtqemud.socket

# Check if virbr0 (libvirt default bridge) exists, if not start default network
if ! ifconfig | grep -q virbr0; then
    echo "virbr0 not found, starting libvirt default network..."
    virsh net-start default 2>/dev/null || true
    virsh net-autostart default 2>/dev/null || true
    sleep 2
fi

# Use virbr0 if it exists, otherwise use the custom 'switch' bridge
if ifconfig | grep -q virbr0; then
    echo "Using virbr0 (libvirt default bridge) for qemu-if scripts"
    sed -i 's/switch=switch/switch=virbr0/g' /etc/qemu-if*
else
    echo "virbr0 not available, using custom 'switch' bridge"
fi


