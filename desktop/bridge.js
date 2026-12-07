const nativeBridge = window.webkit.messageHandlers.gateway;

window.fetch = async (path, options) => {
  const result = await nativeBridge.postMessage({path, body: options?.body ?? "{}"});
  return {ok: result.ok, json: async () => result.payload};
};

window.saveGatewayReport = (name, content) => nativeBridge.postMessage({name, content});
