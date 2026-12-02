const {contextBridge, ipcRenderer} = require('electron');

contextBridge.exposeInMainWorld('browser', {
  command: (name, input) => ipcRenderer.invoke('browser:command', name, input),
  onState: callback => ipcRenderer.on('browser:state', (_event, state) => callback(state)),
});
