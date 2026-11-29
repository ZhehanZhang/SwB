import type { Page } from '@playwright/test';

export async function headerInkGaps(page: Page, png: Buffer) {
  return page.locator('[data-header-controls]').evaluate(async (controls, source) => {
    const image = new Image();
    image.src = source;
    await image.decode();
    const canvas = document.createElement('canvas');
    canvas.width = image.naturalWidth;
    canvas.height = image.naturalHeight;
    const context = canvas.getContext('2d')!;
    context.drawImage(image, 0, 0);
    const { data } = context.getImageData(0, 0, canvas.width, canvas.height);
    const scale = window.devicePixelRatio;

    const control = (name: string) => controls.querySelector(`[data-header-item="${name}"]`)!;
    const glyph = (name: string) => control(name).querySelector('svg')!.getBoundingClientRect();

    const ink = (box: DOMRect, controlBox: DOMRect) => {
      let left = Infinity;
      let right = -Infinity;
      for (let x = Math.floor(box.left * scale); x < Math.ceil(box.right * scale); x++) {
        for (let y = Math.floor(box.top * scale); y < Math.ceil(box.bottom * scale); y++) {
          const row = y * canvas.width;
          const pixel = (row + x) * 4;
          const background = (row + Math.floor((controlBox.left - 1) * scale)) * 4;
          if (data[pixel] === data[background] && data[pixel + 1] === data[background + 1]
            && data[pixel + 2] === data[background + 2]) continue;
          left = Math.min(left, x / scale);
          right = Math.max(right, (x + 1) / scale);
          break;
        }
      }
      if (!Number.isFinite(left)) throw new Error(`No header ink in ${JSON.stringify(box.toJSON())}`);
      return { left, right };
    };

    const fullSearch = control('search').getBoundingClientRect();
    const search = fullSearch.width
      ? ink(fullSearch, fullSearch)
      : ink(glyph('search-icon'), control('search-icon').getBoundingClientRect());
    const version = control('version').getBoundingClientRect();
    const labelRange = document.createRange();
    labelRange.selectNodeContents(control('version').querySelector('span > span')!);
    const label = ink(labelRange.getBoundingClientRect(), version);
    const chevron = ink(glyph('version'), version);
    const [address, language, github] = ['address', 'language', 'github'].map((name) =>
      ink(glyph(name), control(name).getBoundingClientRect()));
    return [label.left - search.right, address.left - chevron.right, language.left - address.right, github.left - language.right];
  }, 'data:image/png;base64,' + png.toString('base64'));
}
