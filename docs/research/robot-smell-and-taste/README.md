# Store odours as molecules, not data: smell and taste for robots

[中文](README.zh.md) · Paper: [English PDF](paper_en.pdf), [中文 PDF](paper_zh.pdf) · [One-page brief (Chinese)](brief_zh.pdf)

**Status: design, tests on public data, and simulation. No hardware has been built or tested.** Preprint draft v0.2 of 22 December 2026, not peer reviewed.

A robot that must smell and taste for months is not limited by the sensitivity of its sensors. It is limited by sensors that drift, get poisoned and all say much the same thing. This scheme does not look for a more sensitive sensor. It lets the robot compare each sample with an approved one on the spot, and spends consumables only when the cheap checks disagree.

| Level | What is measured | When |
|---|---|---|
| 0 own records | weight, temperature, camera, force, sound | every dish |
| 1 reusable probe | conductivity, before and after the robot adds salt it has weighed | every dish |
| 2 disposables | strip for sodium, potassium, pH, acid and glutamate; a drop of acid or alkali | unknown or suspect dishes |
| 3 smell, compared | trap film, temperature ramp, fresh reference from the approved dish | a few batches a day |

Two products follow: first a **bench instrument** for central kitchens and food plants (levels 1 to 3), then the **robot** (levels 0 and 1 on every dish, smell only on suspicion).

## Main results

| Finding | Number | Basis |
|---|---|---|
| Sixteen metal-oxide sensors are worth about two independent quantities | 1.4–2.6 | public data |
| Three fresh sniffs of the same gas remove most of the drift | concentration off by a factor of 1.35–3.86 without, 1.10–1.29 with | public data |
| A reference one or more months old is no better than none | off by a factor of 1.68 against 1.72 on the same cases | public data |
| Look-alike sensors that were never calibrated do as well as the calibrated ones | off by a factor of 1.19 in both cases | public data |
| One sensor behind a trap film tells more apart than sixteen bare sensors | about 4 against 2 independent quantities | simulation |
| Behind the film, a 1 m column and a photoionisation detector (bench version) show many more peaks | 16 instead of 2 in mixtures of 50 odours | simulation |
| For "same or not" the column helps less | one of 50 odours becomes three times stronger: noticed in 45% of cases instead of 27% | simulation |
| Adding weighed salt calibrates the conductivity probe | 90% of salt errors within 0.18 percentage points, however far the probe has drifted | simulation |
| Six taste readings together catch more cooking mistakes than any one of them | 73% against at most 51% | simulation |

How many references are needed follows from a simple count: one for each gain that drifts on its own. Metal-oxide sensors have one gain per gas, so the reference must be the same dish. A photoionisation detector has a single gain for all gases, so two stable standards are enough, and odour profiles can be stored and shared as data.

What it cannot do: name an arbitrary smell, decide whether food is safe to eat, or measure bitterness, pungency, astringency and texture.

Known weak points: the life of the sorbent film when heated in air, fouling by oil, and the cost of consumables. Cost, yield and manufacturing figures are estimates; most parts have not been quoted.

## Files

| Path | What |
|---|---|
| `paper_en.pdf`, `paper_zh.pdf`, `tex/` | the paper and its LaTeX source |
| `brief_zh.pdf`, `brief/` | one-page brief in Chinese and its source |
| `experiments/01-salt-step/` | experiment 1: procedure and record sheet (Chinese), fit for an ordinary kitchen |
| `review-notes.zh.md` | point-by-point answers to two reviews of v0.1 (Chinese) |
| `code/` | the analyses and simulations; assumed values stand at the top of each script |
| `results/` | the numbers behind the paper, one JSON file per script |
| `figures/` | the figures drawn from `results/` |

## Reproduce

The two public data sets are not redistributed here. Download them once, then run one script (about two minutes on an ordinary computer):

```bash
mkdir -p data
curl -L -o data/uci270.zip "https://archive.ics.uci.edu/static/public/270/gas+sensor+array+drift+dataset+at+different+concentrations.zip"
curl -L -o data/uci362.zip "https://archive.ics.uci.edu/static/public/362/gas+sensors+for+home+activity+monitoring.zip"
python3 -m venv venv
venv/bin/pip install -r code/requirements.txt
PYTHON=venv/bin/python sh reproduce.sh
```

The published numbers were computed with Python 3.13. The figures need the font Noto Sans CJK SC.

To rebuild the documents, run `latexmk -pdf paper_en.tex` and `latexmk -xelatex paper_zh.tex` in `tex/`. The Chinese paper needs `ctex` and the Noto CJK fonts. For the brief, run `npm install`, `npx playwright install chromium` and `node build.mjs` in `brief/`.

Data: [UCI 270](https://doi.org/10.24432/C5MK6M) (gas sensor array drift; its page restricts the data to research use) and [UCI 362](https://doi.org/10.24432/C5BS4F) (home activity monitoring). Please cite their authors, as the paper does.

## Prove it wrong

Table 8 of the paper lists 14 experiments. Each one names the result that would show the scheme to be wrong, and what would change then. Start with [experiment 1](experiments/01-salt-step/README.md): it needs a pot, a scale and a conductivity meter. Reports are welcome, failures above all.

## Licence

Text and figures: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Everything in `code/`, `brief/build.mjs` and `reproduce.sh`: Apache-2.0, as in the rest of the repository. The authors will not patent this scheme; anyone may build, modify and sell it.

The derivations, code, figures and first draft were produced by an AI assistant at the authors' request. See the statement in the paper.
