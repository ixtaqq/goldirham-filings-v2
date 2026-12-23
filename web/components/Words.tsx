import { Fragment } from "react";

/** Our own text, where "10-K" never breaks after its hyphen and a long tag name breaks between
 *  its words. */
export function Words({ children }: { children: string }) {
  return children.split(/(\b(?:10|8)-[KQ]\b|\b(?:[A-Z][a-z]+){4,}\b)/).map((part, n) => {
    if (n % 2 === 0) return part;
    if (part.includes("-")) {
      return (
        <span className="whole" key={n}>
          {part}
        </span>
      );
    }
    return part.split(/(?=[A-Z])/).map((word, m) => (
      <Fragment key={`${n} ${m}`}>
        {m > 0 && <wbr />}
        {word}
      </Fragment>
    ));
  });
}
