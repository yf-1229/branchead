/* =========================================================
   branchead — minimal interactions
   「このページ」の現在地表示と、連絡先・見出しリンクのコピーのみ。
   ========================================================= */
(() => {
  'use strict';

  const doc = document;

  const copyText = async (text) => {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch (_) {
      const temp = doc.createElement('textarea');
      temp.value = text;
      temp.setAttribute('readonly', '');
      temp.style.position = 'fixed';
      temp.style.opacity = '0';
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

      let current = targets[0];
      targets.forEach((target) => {
        if (target.getBoundingClientRect().top <= line) current = target;
      });
      // 最後まで到達したら最下部の項目を選ぶ
      if (window.innerHeight + window.scrollY >= doc.body.scrollHeight - 2) {
        current = targets[targets.length - 1];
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
    });
  });
})();
