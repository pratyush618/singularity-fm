import { defineConfig } from 'astro/config';
import starlight from '@astrojs/starlight';
import mermaid from 'astro-mermaid';

export default defineConfig({
  site: 'https://pratyush618.github.io',
  base: '/singularity-fm',
  integrations: [
    mermaid({
      mermaidConfig: {
        theme: 'dark',
        themeVariables: {
          darkMode: true,
          background: '#0f1115',
          primaryColor: '#1a3a2a',
          primaryTextColor: '#d4d7dd',
          primaryBorderColor: '#2e7d32',
          secondaryColor: '#1a1d25',
          secondaryTextColor: '#d4d7dd',
          secondaryBorderColor: '#40444b',
          tertiaryColor: '#161820',
          tertiaryTextColor: '#d4d7dd',
          lineColor: '#5a6070',
          textColor: '#d4d7dd',
          mainBkg: '#1a1d25',
          nodeBorder: '#2e7d32',
          clusterBkg: '#14161c',
          clusterBorder: '#2a2d35',
          titleColor: '#e0e3e8',
          edgeLabelBackground: '#1a1d25',
          nodeTextColor: '#d4d7dd',
        },
      },
    }),
    starlight({
      title: 'Singularity',
      description: 'A production-ready, modular Python backend template.',
      logo: {
        dark: './src/assets/logo-dark.svg',
        light: './src/assets/logo-light.svg',
        replacesTitle: false,
      },
      social: {
        github: 'https://github.com/pratyush618/singularity-fm',
      },
      favicon: '/favicon.svg',
      customCss: ['./src/styles/custom.css'],
      head: [
        {
          tag: 'script',
          content: `
          (function() {
            document.addEventListener('DOMContentLoaded', function() {
              // Build modal DOM
              var modal = document.createElement('div');
              modal.id = 'mermaid-modal';
              modal.innerHTML =
                '<div class="mm-backdrop"></div>' +
                '<div class="mm-toolbar">' +
                  '<span class="mm-zoom-label">100%</span>' +
                  '<button class="mm-btn" data-action="zoom-in" title="Zoom in">+</button>' +
                  '<button class="mm-btn" data-action="zoom-out" title="Zoom out">&minus;</button>' +
                  '<button class="mm-btn" data-action="reset" title="Reset view">&#8634;</button>' +
                  '<button class="mm-btn mm-close" data-action="close" title="Close (Esc)">&times;</button>' +
                '</div>' +
                '<div class="mm-viewport"><img class="mm-img" /></div>';
              document.body.appendChild(modal);

              var backdrop  = modal.querySelector('.mm-backdrop');
              var viewport  = modal.querySelector('.mm-viewport');
              var img       = modal.querySelector('.mm-img');
              var zoomLabel = modal.querySelector('.mm-zoom-label');
              var scale = 1, panning = false, panStartX = 0, panStartY = 0, sLeft = 0, sTop = 0;

              function openModal(svgEl) {
                // Serialize SVG to a data URL and display as <img>
                var serializer = new XMLSerializer();
                var svgStr = serializer.serializeToString(svgEl);
                var blob = new Blob([svgStr], { type: 'image/svg+xml;charset=utf-8' });
                var url = URL.createObjectURL(blob);

                img.onload = function() {
                  URL.revokeObjectURL(url);
                  // Center after image loads
                  viewport.scrollLeft = Math.max(0, (img.offsetWidth - viewport.clientWidth) / 2);
                  viewport.scrollTop = Math.max(0, (img.offsetHeight - viewport.clientHeight) / 2);
                };
                img.src = url;
                scale = 1;
                img.style.transform = 'scale(1)';
                zoomLabel.textContent = '100%';
                modal.classList.add('open');
                document.body.style.overflow = 'hidden';
              }

              function closeModal() {
                modal.classList.remove('open');
                document.body.style.overflow = '';
                img.src = '';
              }

              function setZoom(newScale) {
                scale = Math.min(Math.max(0.25, newScale), 5);
                img.style.transform = 'scale(' + scale + ')';
                zoomLabel.textContent = Math.round(scale * 100) + '%';
              }

              // Toolbar
              modal.querySelectorAll('.mm-btn').forEach(function(btn) {
                btn.addEventListener('click', function(e) {
                  e.stopPropagation();
                  var a = btn.dataset.action;
                  if (a === 'close')    closeModal();
                  if (a === 'zoom-in')  setZoom(scale + 0.25);
                  if (a === 'zoom-out') setZoom(scale - 0.25);
                  if (a === 'reset') {
                    setZoom(1);
                    viewport.scrollLeft = Math.max(0, (img.offsetWidth - viewport.clientWidth) / 2);
                    viewport.scrollTop = Math.max(0, (img.offsetHeight - viewport.clientHeight) / 2);
                  }
                });
              });

              // Close
              backdrop.addEventListener('click', closeModal);
              document.addEventListener('keydown', function(e) {
                if (e.key === 'Escape' && modal.classList.contains('open')) closeModal();
              });

              // Wheel zoom
              viewport.addEventListener('wheel', function(e) {
                e.preventDefault();
                setZoom(scale + (e.deltaY > 0 ? -0.15 : 0.15));
              }, { passive: false });

              // Drag pan
              viewport.addEventListener('mousedown', function(e) {
                panning = true;
                viewport.style.cursor = 'grabbing';
                panStartX = e.clientX; panStartY = e.clientY;
                sLeft = viewport.scrollLeft; sTop = viewport.scrollTop;
              });
              window.addEventListener('mousemove', function(e) {
                if (!panning) return;
                e.preventDefault();
                viewport.scrollLeft = sLeft - (e.clientX - panStartX);
                viewport.scrollTop  = sTop  - (e.clientY - panStartY);
              });
              window.addEventListener('mouseup', function() {
                if (panning) { panning = false; viewport.style.cursor = 'grab'; }
              });

              // Bind click on mermaid containers
              function bindDiagrams() {
                document.querySelectorAll('pre.mermaid').forEach(function(el) {
                  if (el.dataset.mmBound) return;
                  var svg = el.querySelector('svg');
                  if (!svg) return;
                  el.dataset.mmBound = '1';
                  el.addEventListener('click', function() { openModal(svg); });
                });
              }

              // MutationObserver for client-rendered SVGs
              new MutationObserver(bindDiagrams).observe(document.body, { childList: true, subtree: true });
              bindDiagrams();
              setTimeout(bindDiagrams, 2000);
              setTimeout(bindDiagrams, 5000);
            });
          })();
          `,
        },
      ],
      editLink: {
        baseUrl: 'https://github.com/pratyush618/singularity-fm/edit/master/docs/',
      },
      sidebar: [
        {
          label: 'Getting Started',
          items: [
            { label: 'Installation', slug: 'getting-started/installation' },
            { label: 'Project Structure', slug: 'getting-started/project-structure' },
            { label: 'Configuration', slug: 'getting-started/configuration' },
          ],
        },
        {
          label: 'Guides',
          items: [
            { label: 'Services', slug: 'guides/services' },
            { label: 'Hooks & Lifecycle', slug: 'guides/hooks' },
            { label: 'Inter-Service RPC', slug: 'guides/rpc' },
            { label: 'Webhooks', slug: 'guides/webhooks' },
            { label: 'Background Tasks', slug: 'guides/background-tasks' },
            { label: 'Database Scripts', slug: 'guides/scripts' },
            { label: 'CLI Tools', slug: 'guides/cli' },
            { label: 'Testing', slug: 'guides/testing' },
          ],
        },
        {
          label: 'Architecture',
          items: [
            { label: 'Overview', slug: 'architecture/overview' },
            { label: 'Dependency Injection', slug: 'architecture/dependency-injection' },
            { label: 'Database & Migrations', slug: 'architecture/database-and-migrations' },
            { label: 'Middleware & Security', slug: 'architecture/middleware-and-security' },
          ],
        },
        {
          label: 'API Reference',
          items: [
            { label: 'Service API', slug: 'reference/service-api' },
            { label: 'RPC API', slug: 'reference/rpc-api' },
            { label: 'Task API', slug: 'reference/task-api' },
            { label: 'CLI Reference', slug: 'reference/cli-reference' },
            { label: 'Configuration Reference', slug: 'reference/configuration-reference' },
          ],
        },
        { label: 'Contributing', slug: 'contributing' },
      ],
    }),
  ],
});
