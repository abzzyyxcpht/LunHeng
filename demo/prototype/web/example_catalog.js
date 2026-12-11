'use strict';

(() => {
  const catalog = document.getElementById('example-catalog');
  const opener = document.getElementById('open-examples');
  opener.addEventListener('click', event => {
    if (!catalog.open) {
      catalog.showModal();
      const target = event.detail === 0 ? catalog.querySelector('[data-example]') : document.getElementById('example-catalog-title');
      target.focus({preventScroll: true});
    }
  });
  document.getElementById('close-examples').addEventListener('click', () => catalog.close());
  catalog.addEventListener('close', () => opener.focus({preventScroll: true}));
  // Ticket shortcuts belong to the workbench behind the open catalog.
  catalog.addEventListener('keydown', event => event.stopPropagation());
  const outside = event => {
    const bounds = catalog.getBoundingClientRect();
    return event.target === catalog && (event.clientX < bounds.left || event.clientX > bounds.right ||
      event.clientY < bounds.top || event.clientY > bounds.bottom);
  };
  let onBackdrop = false;
  catalog.addEventListener('pointerdown', event => { onBackdrop = outside(event); });
  catalog.addEventListener('click', event => {
    if (onBackdrop && outside(event)) catalog.close();
    onBackdrop = false;
  });
})();
