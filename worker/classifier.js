// Pure-JS TF-IDF + logistic-regression router, matching the scikit-learn
// pipeline in evaluation/profile.py (build_classifier) exactly. The Worker
// cannot run Python, so train/export_weights.py ships the fitted model as
// weights.json and this file re-implements inference.
//
// Reproduced sklearn settings (TfidfVectorizer defaults used at export):
//   strip_accents='unicode'  -> NFKD then drop combining marks
//   lowercase=True
//   token_pattern=r"(?u)\b\w\w+\b"
//   ngram_range=(1,2)
//   sublinear_tf=True        -> tf = 1 + ln(count)
//   smooth_idf=True          -> idf = ln((1+n)/(1+df)) + 1   (precomputed at export)
//   use_idf=True, min_df=1
//   norm='l2'                -> L2-normalise the tf*idf vector
// LogisticRegression: decision = x . coef + intercept ; p = sigmoid(decision)
//
// train/parity_check.js asserts this file returns the same probabilities as
// Python (train/python_probs.json) to 1e-6 before any deploy.

const TOKEN_RE = /\b\w\w+\b/g; // JS \w == [A-Za-z0-9_]

function stripAccents(s) {
  return s.normalize("NFKD").replace(/[\u0300-\u036f]/g, "");
}

function tokenize(text) {
  // strip accents first, then lowercase (sklearn _preprocess order)
  return stripAccents(String(text)).toLowerCase().match(TOKEN_RE) || [];
}

function addNgrams(tokens, n, counts) {
  for (let i = 0; i + n <= tokens.length; i++) {
    const gram = n === 1 ? tokens[i] : tokens.slice(i, i + n).join(" ");
    counts.set(gram, (counts.get(gram) || 0) + 1);
  }
}

export class Classifier {
  constructor(weights) {
    this.idf = weights.idf;
    this.weights = weights.weights;
    this.bias = weights.bias;
    this.threshold = weights.threshold ?? 0.5;
    this.size = weights.vocabulary.length;
    this.vocabIndex = new Map();
    weights.vocabulary.forEach((term, i) => this.vocabIndex.set(term, i));
  }

  vectorize(text) {
    const tokens = tokenize(text);
    const counts = new Map();
    addNgrams(tokens, 1, counts);
    addNgrams(tokens, 2, counts);

    const vector = new Float64Array(this.size);
    for (const [term, count] of counts) {
      const idx = this.vocabIndex.get(term);
      if (idx === undefined) continue;
      vector[idx] = (1 + Math.log(count)) * this.idf[idx];
    }

    let sumSquares = 0;
    for (let i = 0; i < this.size; i++) sumSquares += vector[i] * vector[i];
    const norm = Math.sqrt(sumSquares);
    if (norm > 0) {
      for (let i = 0; i < this.size; i++) vector[i] /= norm;
    }
    return vector;
  }

  predict(text) {
    const x = this.vectorize(text);
    let logit = this.bias;
    for (let i = 0; i < this.size; i++) logit += x[i] * this.weights[i];
    const probability = 1 / (1 + Math.exp(-logit));
    const hard = probability >= this.threshold;
    return { probability, hard, label: hard ? "hard" : "easy" };
  }
}
