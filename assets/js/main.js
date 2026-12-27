/* =========================================================
   branchead — minimal interactions
   「このページ」の現在地表示、開発ログの絞り込み、
   問い合わせ種別に応じた mailto、連絡先・見出しリンクのコピー。
   ========================================================= */
(() => {
  'use strict';

  /* ---------- 問い合わせ種別ごとの mailto テンプレート（純粋関数） ---------- */
  const INQUIRY_ADDRESS = 'branchead@zohomail.jp';
  const INQUIRY_TYPES = {
    try: {
      subject: '[branchead] 使ってみたい',
      body: '対象プロダクト: \n\n使ってみたいこと・きっかけ: \n\n聞きたいこと: \n',
    },
    fix: {
      subject: '[branchead] 直してほしい',
      body: '対象プロダクト: \n\n直してほしい内容: \n\nそのときの状況: \n',
    },
    together: {
      subject: '[branchead] 一緒にやりたい',
      body: '対象プロダクト: \n\n一緒にやりたいこと: \n\n検討したい内容: \n',
    },
    other: {
      subject: '[branchead] その他',
      body: '対象プロダクト: \n\n内容: \n\n聞きたいこと: \n',
    },
  };

  const buildInquiryMailto = (type) => {
    const t = INQUIRY_TYPES[type] || INQUIRY_TYPES.other;
    const subject = encodeURIComponent(t.subject);
    const body = encodeURIComponent(t.body);
    return `mailto:${INQUIRY_ADDRESS}?subject=${subject}&body=${body}`;
  };

  // テスト環境（node 等）向けに純粋関数だけ公開する。ブラウザでは何も起きない。
  if (typeof module !== 'undefined' && module.exports) {
    module.exports = { buildInquiryMailto, INQUIRY_TYPES, INQUIRY_ADDRESS };
  }
  if (typeof document === 'undefined') return;

  const doc = document;

  /* スクリーンリーダーへのライブリージョン通知。
     連続した通知を確実に読み上げさせるため、一度空にしてから設定する。 */
  const live = doc.getElementById('live');
  const announce = (message) => {
    if (!live) return;
    live.textContent = '';
    window.setTimeout(() => { live.textContent = message; }, 50);
  };

  const copyText = async (text) => {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch (_) {
      // CSP style-src 'self' ではインライン style が使えないためクラスで隠す
      const temp = doc.createElement('textarea');
      temp.value = text;
      temp.setAttribute('readonly', '');
      temp.classList.add('visually-hidden');
      doc.body.appendChild(temp);
      temp.select();
      try { doc.execCommand('copy'); } catch (__) { /* 無視 */ }
      temp.remove();
      return true;
    }
  };

  const flash = (button, label) => {
    if (!label) return;
    const original = label.textContent;
    button.classList.add('is-copied');
    label.textContent = 'コピーしました';
    window.setTimeout(() => {
      button.classList.remove('is-copied');
      label.textContent = original;
    }, 2000);
  };

  /* ---------- このページ: 現在地 ---------- */
  const tocLinks = Array.from(doc.querySelectorAll('.toc a[href^="#"]'));
  const targets = tocLinks
    .map((link) => doc.getElementById(link.getAttribute('href').slice(1)))
    .filter(Boolean);

  if (targets.length) {
    let ticking = false;

    const update = () => {
      ticking = false;
      const offset = parseFloat(
        getComputedStyle(doc.documentElement).getPropertyValue('--head-h')
      ) || 56;
      const line = offset + 32;

      // 絞り込みで非表示の記録は現在地の判定から除く
      const visible = targets.filter((t) => !t.hasAttribute('hidden'));
      const pool = visible.length ? visible : targets;

      let current = pool[0];
      pool.forEach((target) => {
        if (target.getBoundingClientRect().top <= line) current = target;
      });
      // 最後まで到達したら最下部の項目を選ぶ
      if (window.innerHeight + window.scrollY >= doc.body.scrollHeight - 2) {
        current = pool[pool.length - 1];
      }

      tocLinks.forEach((link) => {
        const active = link.getAttribute('href') === '#' + current.id;
        link.classList.toggle('is-active', active);
        if (active) {
          link.setAttribute('aria-current', 'true');
        } else {
          link.removeAttribute('aria-current');
        }
      });
    };

    const onScroll = () => {
      if (ticking) return;
      ticking = true;
      window.requestAnimationFrame(update);
    };

    window.addEventListener('scroll', onScroll, { passive: true });
    window.addEventListener('resize', onScroll);
    update();
  }

  /* ---------- 連絡先のコピー ---------- */
  doc.querySelectorAll('[data-copy]').forEach((button) => {
    button.addEventListener('click', async () => {
      const text = button.dataset.copy || '';
      if (!text) return;
      await copyText(text);
      flash(button, button.querySelector('span') || button);
      announce('コピーしました');
    });
  });

  /* ---------- 見出しのリンクをコピー ---------- */
  doc.querySelectorAll('[data-anchor]').forEach((button) => {
    button.addEventListener('click', async () => {
      const id = button.dataset.anchor;
      const url = location.origin + location.pathname + '#' + id;
      history.replaceState(null, '', '#' + id);
      await copyText(url);
      button.classList.add('is-copied');
      window.setTimeout(() => button.classList.remove('is-copied'), 1200);
      announce('セクションへのリンクをコピーしました');
    });
  });

  /* ---------- 開発ログのプロダクト別絞り込み（dev-log.html のみ） ---------- */
  const filterBar = doc.querySelector('.logfilter');
  if (filterBar) {
    const filterButtons = Array.from(filterBar.querySelectorAll('[data-filter]'));
    const logItems = Array.from(doc.querySelectorAll('.log__item[data-product]'));
    const countEl = filterBar.querySelector('.logfilter__count');

    const applyFilter = (key) => {
      let shown = 0;
      logItems.forEach((item) => {
        const show = key === 'all' || item.dataset.product === key;
        if (show) {
          item.removeAttribute('hidden');
          shown += 1;
        } else {
          item.setAttribute('hidden', '');
        }
      });
      filterButtons.forEach((btn) => {
        btn.setAttribute('aria-pressed', btn.dataset.filter === key ? 'true' : 'false');
      });
      if (countEl) {
        countEl.textContent = key === 'all'
          ? `全 ${shown} 件を表示中`
          : `${shown} 件を表示中（全 ${logItems.length} 件）`;
      }
    };

    filterButtons.forEach((btn) => {
      btn.addEventListener('click', () => applyFilter(btn.dataset.filter));
    });
  }

  /* ---------- フッターの年号を現在年に ---------- */
  doc.querySelectorAll('[data-year]').forEach((el) => {
    el.textContent = String(new Date().getFullYear());
  });

  /* ---------- 問い合わせの種類に応じた mailto（index.html のみ） ---------- */
  const inqMail = doc.getElementById('inq-mail');
  const inqRadios = Array.from(doc.querySelectorAll('input[name="inq-type"]'));
  if (inqMail && inqRadios.length) {
    const applyInquiry = () => {
      const checked = doc.querySelector('input[name="inq-type"]:checked');
      inqMail.setAttribute('href', buildInquiryMailto(checked ? checked.value : 'other'));
    };
    inqRadios.forEach((radio) => radio.addEventListener('change', applyInquiry));
    applyInquiry();
  }
})();
