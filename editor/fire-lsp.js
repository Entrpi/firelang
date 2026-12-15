#!/usr/bin/env node
'use strict';

const { createConnection, TextDocuments, TextDocumentSyncKind } = require('vscode-languageserver/node');
const { TextDocument } = require('vscode-languageserver-textdocument');
const { URI } = require('vscode-uri');
const path = require('node:path');
const { check, projectFile } = require('./compiler');
const language = require('./language');

const connection = createConnection(process.stdin, process.stdout);
const documents = new TextDocuments(TextDocument);
const states = new Map();
let settings;

connection.onInitialize(params => {
  settings = params.initializationOptions || {};
  return { capabilities: {
    textDocumentSync: { openClose: true, change: TextDocumentSyncKind.Incremental, save: true },
    hoverProvider: true,
    completionProvider: { triggerCharacters: ['.'] },
    definitionProvider: true,
  } };
});

function cancel(state) {
  if (!state) return;
  clearTimeout(state.timer);
  state.controller.abort();
}

function schedule(document, reason) {
  const { uri, version } = document;
  const old = states.get(uri);
  cancel(old);
  const text = document.getText();
  const state = {
    document, text, project: projectFile(uri), controller: new AbortController(),
    index: language.index(text), imports: reason === 'edit' ? old.imports : new Map(),
  };
  states.set(uri, state);
  const publish = diagnostics => connection.sendDiagnostics({ uri, version, diagnostics });
  const editing = reason === 'edit' || reason === 'mainEdit';
  const skip = settings.trusted === false || (editing && settings.checkOnChange === false);
  if (skip || old?.hadError) publish([]);
  if (skip) return;
  state.timer = setTimeout(async () => {
    let result;
    try {
      result = await check(state, settings.compilerPath, documents);
    } catch (error) {
      result = { error: { message: error.message } };
    }
    // TextDocuments mutates documents in place. Identity guards even same-version
    // rechecks caused by a new lock, settings change or an unsaved main file.
    if (states.get(uri) !== state) return;
    state.imports = result.prefix ? language.index(result.prefix).globals : new Map();
    state.notes = result.notes;
    state.hadError = !!result.error;
    publish(result.error ? [language.diagnostic(state, result.error)] : []);
  }, editing ? 180 : 0);
}

function updateTests(uri, reason = 'dependency') {
  const project = projectFile(uri);
  if (!project || project.test) return;
  for (const state of states.values()) {
    if (state.project?.test && state.project.main === project.main) schedule(state.document, reason);
  }
}

documents.onDidChangeContent(({ document }) => {
  const edit = states.has(document.uri);
  schedule(document, edit ? 'edit' : 'open');
  updateTests(document.uri, edit ? 'mainEdit' : 'dependency');
});
documents.onDidSave(({ document }) => {
  schedule(document, 'save');
  updateTests(document.uri);
});
documents.onDidClose(({ document: { uri } }) => {
  cancel(states.get(uri));
  states.delete(uri);
  connection.sendDiagnostics({ uri, diagnostics: [] });
  updateTests(uri);
});
connection.onDidChangeWatchedFiles(({ changes }) => {
  for (const { uri } of changes) {
    const file = URI.parse(uri).fsPath;
    if (path.basename(file) === 'main.fire') updateTests(uri);
    else {
      for (const state of states.values()) {
        if (state.project?.root === path.dirname(file)) schedule(state.document, 'dependency');
      }
    }
  }
});
connection.onNotification('fire/settings', next => {
  settings = next;
  for (const state of states.values()) schedule(state.document, 'settings');
});
function request(handler) {
  return ({ textDocument, position }) => {
    const state = states.get(textDocument.uri);
    return state ? handler(state, state.document.offsetAt(position)) : null;
  };
}
connection.onHover(request(language.hover));
connection.onCompletion(request(language.completion));
connection.onDefinition(request(language.definition));
connection.onShutdown(() => {
  for (const state of states.values()) cancel(state);
  states.clear();
});
documents.listen(connection);
connection.listen();
