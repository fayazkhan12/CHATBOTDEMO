// Parts of DestinoWay that are not open yet. Grocery delivery opens when the site is built with REACT_APP_GROCERY_LIVE=1
// (and the chat server has GROCERY_LIVE=1); until then the menu, the grocery pages and the chat say "coming soon".
export const GROCERY_LIVE = process.env.REACT_APP_GROCERY_LIVE === "1";
