// Output documents are untrusted. Only emit our own markup for the report format.
// No raw HTML, external images, links, or Mermaid code is executed in this page.
function reportMarkdown(source,formatCell=value=>value) {
  const rows=String(source).replace(/^\uFEFF/,'').replace(/\r\n?/g,'\n').split('\n');
  const inline=value=>String(value).split(/(\x60[^\x60]+\x60)/g).map((part,i)=>
    i%2?'<code>'+esc(part.slice(1,-1))+'</code>':esc(part)
      .replace(/\*\*([^*]+)\*\*/g,'<strong>$1</strong>')
      .replace(/&lt;br\s*\/?&gt;/gi,'<br>')).join('');
  const cells=line=>line.trim().replace(/^\||\|$/g,'').split(/(?<!\\)\|/).map(s=>s.replace(/\\\|/g,'|').trim());
  const isTable=i=>rows[i]?.includes('|')&&rows[i+1]?.includes('|')&&cells(rows[i+1]).every(c=>/^:?-{2,}:?$/.test(c));
  const bullet=/^\s*([-*+]|\d+[.)])\s+(.*)/;
  const html=[];
  for(let i=0;i<rows.length;) {
    const line=rows[i].trim();
    if(!line){i++;continue}
    const head=line.match(/^(#{1,6})\s+(.+)/);
    if(head){
      const h='h'+Math.min(6,head[1].length+2);
      html.push('<'+h+'>'+inline(head[2])+'</'+h+'>');
      i++;continue;
    }
    if(isTable(i)) {
      const headers=cells(line);
      i+=2;
      const body=[];
      while(i<rows.length && rows[i].includes('|') && !isTable(i)){
        const row=cells(rows[i++]);
        body.push('<tr>'+headers.map((_,j)=>'<td>'+inline(formatCell(row[j]??''))+'</td>').join('')+'</tr>');
      }
      html.push('<div class="vr-scroll"><table><thead><tr>'+headers.map(h=>'<th>'+inline(h)+'</th>').join('')+
        '</tr></thead><tbody>'+body.join('')+'</tbody></table></div>');
      continue;
    }
    if(/^\x60{3}/.test(line)){
      const code=[];
      for(i++;i<rows.length&&!/^\s*\x60{3}/.test(rows[i]);i++)code.push(rows[i]);
      html.push('<pre><code>'+esc(code.join('\n'))+'</code></pre>');
      i++;continue;
    }
    if(bullet.test(line)){
      const tag=/^\d/.test(line)?'ol':'ul';
      const items=[];
      while(i<rows.length&&bullet.test(rows[i])&&(/^\s*\d/.test(rows[i])===(tag==='ol'))){
        items.push('<li>'+inline(rows[i++].match(bullet)[2])+'</li>');
      }
      html.push('<'+tag+'>'+items.join('')+'</'+tag+'>');continue;
    }
    if(/^(-{3,}|\*{3,})$/.test(line))html.push('<hr>');
    else if(line.startsWith('>'))html.push('<blockquote>'+inline(line.slice(1).trim())+'</blockquote>');
    else html.push('<p>'+inline(line)+'</p>');
    i++;
  }
  return '<div class="vr-markdown">'+html.join('')+'</div>';
}
