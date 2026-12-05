#!/bin/sh
# For git enthusiasts: keep the whole toolkit as a git clone on the router.
#   wget -qO- https://raw.githubusercontent.com/fast-iq/awg-router-dist/main/git-mode.sh | sh
# After this, updates are:   awg-update   (git pull + rerun the installer)
set -e
command -v git >/dev/null 2>&1 || apk add git || apk add git-lite
D=/etc/awg-dist
if [ -d "$D/.git" ]; then
	echo "* existing clone, pulling"
	git -C "$D" pull --ff-only
else
	git clone --depth 1 https://github.com/fast-iq/awg-router-dist.git "$D"
fi
cat > /usr/bin/awg-update <<'EOF'
#!/bin/sh
set -e
git -C /etc/awg-dist pull --ff-only
sh /etc/awg-dist/install.sh
EOF
chmod +x /usr/bin/awg-update
echo "Done. Now run: sh $D/install.sh   (and later just: awg-update)"
