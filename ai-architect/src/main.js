import './styles/main.css';
import { ShowcaseAnimationController } from './animation/showcaseController.js';
import { mountHomepageLayout } from './ui/appLayout.js';
import { initChatController } from './ui/chatController.js';
import { initInteractionsController } from './ui/interactionsController.js';

function bootstrapAIArchitect() {
  const rootEl = document.getElementById('app');
  if (!rootEl) return;

  const elements = mountHomepageLayout(rootEl);
  const showcaseController = new ShowcaseAnimationController(elements);

  initChatController(elements, showcaseController, (draft) => {
    window.dispatchEvent(new CustomEvent('ai-architect:start-design', { detail: draft }));
  });

  initInteractionsController(elements, showcaseController);
  showcaseController.init();

  import('./ui/workspaceController.js')
    .then(({ initWorkspaceController }) => {
      initWorkspaceController(elements, showcaseController);
    })
    .catch(() => {});
}

bootstrapAIArchitect();
