import { Fragment } from 'react';

const INLINE_TOKEN = /(\[S\d+\]|\*\*[^*\n]+\*\*|\*[^*\n]+\*|`[^`\n]+`)/g;

function Inline({ text, sources, onCitation }) {
  const parts = text.split(INLINE_TOKEN).filter((part) => part !== '');
  return parts.map((part, index) => {
    const citation = /^\[S(\d+)\]$/.exec(part);
    if (citation) {
      const number = Number(citation[1]);
      const known = sources?.some((source) => source.index === number);
      if (!known) {
        return (
          <span key={index} className="citation citation-unknown" title="Source not available">
            {number}
          </span>
        );
      }
      return (
        <button
          key={index}
          type="button"
          className="citation"
          title={`Jump to source ${number}`}
          onClick={() => onCitation?.(number)}
        >
          {number}
        </button>
      );
    }
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
      return <strong key={index}>{part.slice(2, -2)}</strong>;
    }
    if (part.startsWith('*') && part.endsWith('*') && part.length > 2) {
      return <em key={index}>{part.slice(1, -1)}</em>;
    }
    if (part.startsWith('`') && part.endsWith('`') && part.length > 2) {
      return (
        <code key={index} className="inline-code">
          {part.slice(1, -1)}
        </code>
      );
    }
    return <Fragment key={index}>{part}</Fragment>;
  });
}

function TextBlocks({ text, sources, onCitation }) {
  const blocks = text.split(/\n{2,}/);
  return blocks.map((block, blockIndex) => {
    const trimmed = block.trim();
    if (!trimmed) return null;

    const heading = /^(#{1,4})\s+(.+)$/.exec(trimmed);
    if (heading && !trimmed.includes('\n')) {
      const level = heading[1].length;
      const Tag = level <= 2 ? 'h3' : 'h4';
      return (
        <Tag key={blockIndex} className="rich-heading">
          <Inline text={heading[2]} sources={sources} onCitation={onCitation} />
        </Tag>
      );
    }

    const lines = trimmed.split('\n');
    if (lines.every((line) => /^\s*[-*•]\s+/.test(line))) {
      return (
        <ul key={blockIndex} className="rich-list">
          {lines.map((line, index) => (
            <li key={index}>
              <Inline
                text={line.replace(/^\s*[-*•]\s+/, '')}
                sources={sources}
                onCitation={onCitation}
              />
            </li>
          ))}
        </ul>
      );
    }

    if (lines.every((line) => /^\s*\d+[.)]\s+/.test(line))) {
      return (
        <ol key={blockIndex} className="rich-list">
          {lines.map((line, index) => (
            <li key={index}>
              <Inline
                text={line.replace(/^\s*\d+[.)]\s+/, '')}
                sources={sources}
                onCitation={onCitation}
              />
            </li>
          ))}
        </ol>
      );
    }

    return (
      <p key={blockIndex}>
        {lines.map((line, index) => (
          <Fragment key={index}>
            {index > 0 && <br />}
            <Inline text={line} sources={sources} onCitation={onCitation} />
          </Fragment>
        ))}
      </p>
    );
  });
}

export default function RichText({ text = '', sources = [], onCitation }) {
  const chunks = text.split(/```/);
  return (
    <div className="rich-text">
      {chunks.map((chunk, index) => {
        if (index % 2 === 1) {
          const lines = chunk.replace(/^\n/, '').split('\n');
          let language = '';
          if (lines.length > 1 && /^[a-zA-Z0-9_+#.-]{1,24}$/.test(lines[0].trim())) {
            language = lines.shift().trim();
          }
          return (
            <div className="code-block" key={`code-${index}`}>
              {language && <span className="code-language">{language}</span>}
              <pre>
                <code>{lines.join('\n').replace(/\n+$/, '')}</code>
              </pre>
            </div>
          );
        }
        return (
          <TextBlocks
            key={`text-${index}`}
            text={chunk}
            sources={sources}
            onCitation={onCitation}
          />
        );
      })}
    </div>
  );
}
