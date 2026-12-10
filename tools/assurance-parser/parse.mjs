// Parse source text only; no target module resolution or execution.
import ts from 'typescript';
import fs from 'node:fs';
const {path, source}=JSON.parse(fs.readFileSync(0,'utf8'));
const root=ts.createSourceFile(path,source,ts.ScriptTarget.Latest,true);
const symbols=[], references=[];
let scopes=[];
const loc=n=>root.getLineAndCharacterOfPosition(n.getStart(root)).line+1;
function name(n) {
  if(n.name && (ts.isIdentifier(n.name)||ts.isStringLiteral(n.name)||ts.isNumericLiteral(n.name))) return n.name.text;
  if(n.parent && ts.isVariableDeclaration(n.parent)&&ts.isIdentifier(n.parent.name)) return n.parent.name.text;
  return '<anonymous@'+loc(n)+':'+root.getLineAndCharacterOfPosition(n.getStart(root)).character+'>';
}
function visit(n){
  const cls=ts.isClassDeclaration(n)||ts.isClassExpression(n);
  const fn=ts.isFunctionDeclaration(n)||ts.isFunctionExpression(n)||ts.isArrowFunction(n)||ts.isMethodDeclaration(n)||ts.isConstructorDeclaration(n)||ts.isGetAccessorDeclaration(n)||ts.isSetAccessorDeclaration(n);
  if(cls||fn){
    scopes.push(name(n));
    if(fn) symbols.push({name:scopes.join('.'),line:loc(n),kind:'typescript_ast_callable'});
  }
  if((ts.isImportDeclaration(n)||ts.isExportDeclaration(n))&&n.moduleSpecifier&&ts.isStringLiteral(n.moduleSpecifier)){
    references.push({scope:scopes.join('.'),line:loc(n),kind:'import_specifier',target:n.moduleSpecifier.text});
  }
  if(ts.isCallExpression(n)){
    const e=n.expression;
    const target=ts.isIdentifier(e)?e.text:ts.isPropertyAccessExpression(e)?e.name.text:null;
    if(target) references.push({scope:scopes.join('.'),line:loc(n),kind:'unresolved_call_name',target});
  }
  ts.forEachChild(n,visit);
  if(cls||fn) scopes.pop();
}
visit(root);
console.log(JSON.stringify({status:root.parseDiagnostics.length?'typescript_ast_partial':'typescript_ast',symbols,references}));
