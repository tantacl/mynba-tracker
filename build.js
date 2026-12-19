// Builds index.html from src.html: run "node build.js" in this folder.
const fs=require("fs"),path=require("path"),d=__dirname;
const s=fs.readFileSync(path.join(d,"src.html"),"utf8"),m=fs.readFileSync(path.join(d,"mig_inline.js"),"utf8"),py=fs.readFileSync(path.join(d,"mynba_tools.py"),"utf8"),gs=fs.readFileSync(path.join(d,"ghstore.js"),"utf8");
if(/<\/script/i.test(gs))throw new Error("ghstore.js must not contain </script");
if(/<\/script/i.test(py))throw new Error("mynba_tools.py must not contain </script");
const out=s.replace("/*__MIGRATION__*/",()=>m).replace("<!--__PYTOOLS__-->",()=>py).replace("/*__GHSTORE__*/",()=>gs);
fs.writeFileSync(path.join(d,"index.html"),out);
new Function(gs);new Function(out.match(/<script>\n\{[\s\S]*?\n<\/script>/)[0].slice(9,-9));console.log("built index.html",out.length,"bytes");
