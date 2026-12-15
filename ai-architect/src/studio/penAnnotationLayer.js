/**
 * Pen / Brush Direct Annotation Layer (Section VI — Bút chỉnh sửa)
 * Transparent HTML5 <canvas> positioned over the 3D/2D design viewport so users can:
 * - Circle an architectural area with a luminous champagne freehand stroke
 * - Draw a directional callout arrow
 * - Drop numbered point markers
 * - Clear strokes & attach the annotated region directly to chat for localized AI editing
 */
export class PenAnnotationLayer {
  constructor(canvasEl, onStrokeComplete) {
    this.canvas = canvasEl;
    this.ctx = canvasEl.getContext('2d');
    this.onStrokeComplete = onStrokeComplete;
    this.enabled = false;
    this.mode = 'circle'; // 'circle' | 'arrow' | 'marker'
    this.strokes = [];
    this.activeStroke = null;
    this.isDrawing = false;

    this._bindEvents();
    this.resize();
    this.resizeObserver = new ResizeObserver(() => this.resize());
    if (canvasEl.parentElement) this.resizeObserver.observe(canvasEl.parentElement);
  }

  setEnabled(enabled) {
    this.enabled = Boolean(enabled);
    this.canvas.classList.toggle('is-active', this.enabled);
    this.canvas.style.pointerEvents = this.enabled ? 'auto' : 'none';
  }

  setMode(mode) {
    this.mode = mode || 'circle';
  }

  clear() {
    this.strokes = [];
    this.activeStroke = null;
    this.isDrawing = false;
    this.render();
  }

  hasAnnotations() {
    return this.strokes.length > 0;
  }

  getSummary() {
    if (this.strokes.length === 0) return null;
    const count = this.strokes.length;
    const last = this.strokes[count - 1];
    const labelMap = {
      circle: 'vùng đã khoanh tròn',
      arrow: 'mũi tên chỉ dẫn',
      marker: `điểm đánh dấu #${count}`,
    };
    return {
      count,
      mode: last.mode,
      label: labelMap[last.mode] || 'vùng ghi chú',
    };
  }

  resize() {
    const parent = this.canvas.parentElement;
    if (!parent) return;
    const w = Math.max(100, parent.clientWidth);
    const h = Math.max(100, parent.clientHeight);
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    this.canvas.width = w * dpr;
    this.canvas.height = h * dpr;
    this.canvas.style.width = `${w}px`;
    this.canvas.style.height = `${h}px`;
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    this.render();
  }

  _getPoint(e) {
    const rect = this.canvas.getBoundingClientRect();
    return {
      x: e.clientX - rect.left,
      y: e.clientY - rect.top,
    };
  }

  _bindEvents() {
    this._onDown = (e) => {
      if (!this.enabled) return;
      e.preventDefault();
      const pt = this._getPoint(e);

      if (this.mode === 'marker') {
        this.strokes.push({ mode: 'marker', points: [pt], index: this.strokes.length + 1 });
        this.render();
        if (typeof this.onStrokeComplete === 'function') this.onStrokeComplete(this.getSummary());
        return;
      }

      this.isDrawing = true;
      this.activeStroke = { mode: this.mode, points: [pt] };
      this.render();
    };

    this._onMove = (e) => {
      if (!this.isDrawing || !this.activeStroke) return;
      const pt = this._getPoint(e);
      if (this.activeStroke.mode === 'arrow') {
        this.activeStroke.points = [this.activeStroke.points[0], pt];
      } else {
        this.activeStroke.points.push(pt);
      }
      this.render();
    };

    this._onUp = () => {
      if (!this.isDrawing || !this.activeStroke) return;
      this.isDrawing = false;
      if (this.activeStroke.points.length >= 2) {
        this.strokes.push(this.activeStroke);
        if (typeof this.onStrokeComplete === 'function') this.onStrokeComplete(this.getSummary());
      }
      this.activeStroke = null;
      this.render();
    };

    this.canvas.addEventListener('pointerdown', this._onDown);
    window.addEventListener('pointermove', this._onMove);
    window.addEventListener('pointerup', this._onUp);
  }

  _drawStroke(stroke) {
    const ctx = this.ctx;
    const pts = stroke.points;
    if (!pts || pts.length === 0) return;

    ctx.save();
    ctx.strokeStyle = '#F4D9AE';
    ctx.fillStyle = '#F4D9AE';
    ctx.shadowColor = 'rgba(244, 217, 174, 0.85)';
    ctx.shadowBlur = 10;
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
    ctx.lineWidth = 2.6;

    if (stroke.mode === 'marker') {
      const p = pts[0];
      ctx.beginPath();
      ctx.arc(p.x, p.y, 12, 0, Math.PI * 2);
      ctx.fillStyle = 'rgba(244, 217, 174, 0.92)';
      ctx.fill();
      ctx.strokeStyle = '#F7F5F0';
      ctx.lineWidth = 1.8;
      ctx.stroke();

      ctx.shadowBlur = 0;
      ctx.fillStyle = '#242A31';
      ctx.font = '700 11px Manrope, sans-serif';
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillText(String(stroke.index || 1), p.x, p.y + 0.5);
    } else if (stroke.mode === 'arrow' && pts.length >= 2) {
      const a = pts[0];
      const b = pts[pts.length - 1];
      ctx.beginPath();
      ctx.moveTo(a.x, a.y);
      ctx.lineTo(b.x, b.y);
      ctx.stroke();

      const angle = Math.atan2(b.y - a.y, b.x - a.x);
      const headLen = 11;
      ctx.beginPath();
      ctx.moveTo(b.x, b.y);
      ctx.lineTo(b.x - headLen * Math.cos(angle - Math.PI / 6), b.y - headLen * Math.sin(angle - Math.PI / 6));
      ctx.lineTo(b.x - headLen * Math.cos(angle + Math.PI / 6), b.y - headLen * Math.sin(angle + Math.PI / 6));
      ctx.closePath();
      ctx.fill();
    } else {
      ctx.beginPath();
      ctx.moveTo(pts[0].x, pts[0].y);
      for (let i = 1; i < pts.length; i++) {
        ctx.lineTo(pts[i].x, pts[i].y);
      }
      ctx.stroke();
    }

    ctx.restore();
  }

  render() {
    if (!this.ctx) return;
    const w = this.canvas.clientWidth || 600;
    const h = this.canvas.clientHeight || 400;
    this.ctx.clearRect(0, 0, w, h);
    this.strokes.forEach((s) => this._drawStroke(s));
    if (this.activeStroke) this._drawStroke(this.activeStroke);
  }

  dispose() {
    this.resizeObserver?.disconnect();
    this.canvas.removeEventListener('pointerdown', this._onDown);
    window.removeEventListener('pointermove', this._onMove);
    window.removeEventListener('pointerup', this._onUp);
  }
}
