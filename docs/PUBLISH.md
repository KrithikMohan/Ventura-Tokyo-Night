# Publish Ventura Tokyo Night independently

Create the empty [destination repository](https://github.com/KrithikMohan/ventura-tokyo-night) yourself without an initial README, license or ignore file. Use the fresh distribution directory. Never push from the working checkout with its upstream history.

From the development root, run `python3 publish_tree.py` only if dist/ventura-tokyo-night has not already been prepared. The allowlist in publish_tree.py copies reviewed source paths and notices only. It refuses an existing destination. Keep any previous export separately before rebuilding. Changes made after export are not synchronized.

Run these commands from the development root in Fish. Check the directory and output before proceeding. The new directory must contain no .git entry before initialization. Git commands below use -C to avoid inadvertently running against the original checkout.

```fish
set release dist/ventura-tokyo-night
git init -b main "$release"
git -C "$release" rev-parse --show-toplevel
git -C "$release" remote -v
git -C "$release" add -- .
git -C "$release" diff --cached --check
git -C "$release" diff --cached --stat
git -C "$release" status --short
git -C "$release" commit -m "Initial release of Ventura Tokyo Night"
git -C "$release" remote add origin https://github.com/KrithikMohan/ventura-tokyo-night.git
git -C "$release" remote -v
```

Confirm there is one new root commit, the only remote points to KrithikMohan/ventura-tokyo-night and the file list contains no local configuration. Then publish yourself.

```fish
git -C "$release" push -u origin main
```

For subsequent work use the independent repository. A clean clone already contains the distribution source. No reference checkout or upstream Git remote is required.
