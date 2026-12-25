FROM python:3.13-slim-bookworm
WORKDIR /srv/studio
RUN apt-get update && apt-get install -y --no-install-recommends fonts-noto-cjk libgomp1 && apt-get clean
COPY requirements.txt ./
COPY engine/requirements.txt ./engine/
RUN pip install --no-cache-dir httpx -r requirements.txt -r engine/requirements.txt && useradd -m studio
COPY engine/scripts/ ./engine/scripts/
COPY engine/schemas/ ./engine/schemas/
COPY dist/ ./dist/
COPY VERSION capture.py accounts.py experience.py planner.py cad.py views.py reports.py run.py studio.py ./
ENV STUDIO_DATA=/home/studio/data PYTHONDONTWRITEBYTECODE=1 PYTHONUTF8=1
USER studio
CMD ["python","run.py"]
