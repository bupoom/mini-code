# mini-code

A small collection of Python scripts I wrote for everyday tasks.

| Script | What it does |
|---|---|
| [`clean_KasiKorn.py`](clean_KasiKorn.py) | Turns statement text copied from the KBank app into a CSV file |
| [`clean_ KrungThai.py`](clean_%20KrungThai.py) | Same idea, for Krungthai |
| [`mp3_tagger.py`](mp3_tagger.py) | Edits MP3 tags (title, artist) and downloads audio from YouTube as MP3 |
| [`tapo_grep.py`](tapo_grep.py) | Watches the power use of a Tapo P110M smart plug live in the terminal |

You need Python 3 installed.

## Bank statement cleaners

1. Copy your transaction text into a file named `data.txt`, in the same folder as the script.
2. Run:

```bash
python3 clean_KasiKorn.py
```

You get `bank_statement.csv` (the Krungthai script writes `bank_statement_v2.csv`). Open it in Excel or Google Sheets.

> `data.txt` and the CSV files contain personal financial data. **Do not commit them.** Add them to `.gitignore`.

## mp3_tagger.py

An interactive tag editor you use by answering questions in the terminal. It can also download audio from a YouTube link in the background.

```bash
pip install mutagen yt-dlp
python3 mp3_tagger.py
```

To download from YouTube you also need [ffmpeg](https://ffmpeg.org/download.html) installed (yt-dlp uses it to convert to MP3).

## tapo_grep.py

Shows how many watts the plug is using, updating continuously, similar to `kubectl ... -w`.

```bash
pip install tapo rich

export TAPO_EMAIL="you@example.com"
export TAPO_PASSWORD="your-tapo-account-password"

python3 tapo_grep.py                  # uses the default IP in the script
python3 tapo_grep.py 192.168.1.115    # or pass your plug's IP
```

Press `Ctrl+C` to quit.

Further reading: [mutagen](https://mutagen.readthedocs.io), [yt-dlp](https://github.com/yt-dlp/yt-dlp), [rich](https://rich.readthedocs.io)
