# nginx-logrot

Nginx access logs get big fast. This rotates `access.log` when it crosses a byte threshold, gzips the closed copy, and keeps a fixed number of numbered archives.

```sh
python logrot.py --dir /var/log/nginx --max-bytes 10485760 --keep 7
```

The active log is truncated after a successful archive.

Run the stdlib tests with `python -m unittest discover -s tests -t .`.

Source: https://github.com/okmare/nginx-logrot
