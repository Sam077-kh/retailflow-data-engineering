# Mac quickstart — beginner walkthrough

1. Extract `retailflow-data-engineering.zip` in Downloads using Finder (double-click the ZIP).
2. Open **Terminal** and run:

   ```bash
   cd ~/Downloads/retailflow-data-engineering
   pwd
   ls
   python3 -m retailflow.cli all
   python3 -m unittest discover -s tests -v
   ```

   The `pwd` output should end in `/Downloads/retailflow-data-engineering`. If it doesn't, do not run Python from the wrong directory.

3. Optional live dashboard (requires internet for package installation):

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   python -m pip install -r requirements.txt
   python -m streamlit run dashboard.py
   ```

4. To publish using GitHub website:
   - Go to [github.com/new](https://github.com/new).
   - Repo name: `retailflow-data-engineering`; choose **Public**, and **do not** create a new README or license (these files are already supplied).
   - Open your new repository and choose **uploading an existing file**.
   - In Finder, open `~/Downloads/retailflow-data-engineering` and select **the files and folders inside**, not the ZIP file or the outer project folder.
   - Use `Command + Shift + .` to show `.github` and `.gitignore`, which Finder hides by default; include those files as well.
   - **Do not upload `.venv` or `data/retailflow.db`**; they're generated locally. If Finder drag-drop of nested folders does not work, use Git commands instead.
   - Commit the files and check that `README.md`, `retailflow/`, `tests/`, and `.github/workflows/` are visible in the repo.

5. Alternative (best for preserving folders) using Git CLI:

   ```bash
   cd ~/Downloads/retailflow-data-engineering
   git init
   git add .
   git commit -m "Add reproducible retail ETL pipeline"
   git branch -M main
   git remote add origin https://github.com/YOUR_USERNAME/retailflow-data-engineering.git
   git push -u origin main
   ```

   First create an **empty** repository on github.com/new. Replace `YOUR_USERNAME` with your own username. GitHub may ask you to authenticate. GitHub password authentication for HTTPS is not supported; use a credential manager or a personal access token if prompted.

6. Optional Streamlit Community Cloud deployment:
   - Go to https://share.streamlit.io/ and choose **Create app**.
   - Choose the public GitHub repository, branch `main`, and main file `dashboard.py`.
   - Deploy; then copy the app URL as an additional demo link.

## Form responses

Only select **Yes** for working knowledge after you can run and explain the ETL steps. Select **Yes** for project experience once you have personally worked through and published the working minor project. Give the actual GitHub repo link, not the local ZIP or a fabricated certificate.
