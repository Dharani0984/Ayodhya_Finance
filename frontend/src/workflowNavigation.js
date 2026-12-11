/** Menus shown on a case are sourced only from the selected workflow stage config. */
export function getConfiguredStageMenus(stageConfig) {
  if (!Array.isArray(stageConfig?.menus)) return [];
  return stageConfig.menus
    .filter(menu => menu && menu.active === true && typeof menu.code === 'string' && typeof menu.screen_key === 'string')
    .slice()
    .sort((a, b) => (a.sort_order || 0) - (b.sort_order || 0));
}

export function getConfiguredMenuSubmenus(menu) {
  if (!Array.isArray(menu?.submenus)) return [];
  return menu.submenus
    .filter(item => item && item.active === true && typeof item.code === 'string')
    .slice()
    .sort((a, b) => (a.sort_order || 0) - (b.sort_order || 0));
}
