# Midstate Title Search

A client-side React search for the Midstate Title records, built with the [Astryx](https://astryx.atmeta.com/) component library and its neutral theme.

## Password protection

The records are published only as `data/records.enc`, encrypted (AES-256-GCM, key from the password with PBKDF2-SHA256, 600,000 rounds). The page asks for the password and decrypts in the browser tab. The plain CSV, the wiki pages and the source PDFs are git-ignored and stay on this computer.

To create or refresh the encrypted file after the wiki changes:

```sh
npm run encrypt
```

It asks for the password twice and nothing is saved. Commit `data/records.enc` and push. To change the password, run it again with the new one.

The encrypted file is downloadable by anyone, so the protection is only as strong as the password: use four or more random words. Anyone you give the password to can read all records.

## Run locally

Install dependencies and start Vite:

```sh
npm install
npm run encrypt   # once, to create data/records.enc
npm run dev
```

For a production check:

```sh
npm run build
npm run preview
```

## Publish with GitHub Pages

1. Push the repository to GitHub with `main` as the default branch.
2. In **Settings → Pages**, set **Source** to **GitHub Actions**.
3. Push to `main`. The included workflow builds and deploys the `dist` directory automatically.

The app searches names, addresses, counties, invoice numbers, and dates. An exact normalized match on the `name` field is treated as an existing title record; partial matches are shown as supporting results.
