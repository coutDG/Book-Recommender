"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";

export interface CarouselItem {
  bookId: string;
  tag?: string;
  titleLine1: string;
  titleLine2?: string;
  desc?: string;
  img?: string;
  ctaText?: string;
  rating?: number | null;
}

export interface CoverFlowCarouselProps {
  items: CarouselItem[];
  sectionLabel?: string;
  autoplay?: boolean;
  autoplayDelay?: number;
  className?: string;
  onCtaClick: (item: CarouselItem) => void;
}

const ChevronLeftIcon = () => <svg aria-hidden="true" width="20" height="20" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="2.5"><path strokeLinecap="round" strokeLinejoin="round" d="M15 19l-7-7 7-7" /></svg>;
const ChevronRightIcon = () => <svg aria-hidden="true" width="20" height="20" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="2.5"><path strokeLinecap="round" strokeLinejoin="round" d="M9 5l7 7-7 7" /></svg>;
const ArrowRightIcon = () => <svg aria-hidden="true" width="15" height="15" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="2.5"><path strokeLinecap="round" strokeLinejoin="round" d="M14 5l7 7m0 0l-7 7m7-7H3" /></svg>;

function CoverImage({ item, className = "" }: { item: CarouselItem; className?: string }) {
  const [failed, setFailed] = useState(false);
  const usable = item.img && !item.img.includes("nophoto") && !failed;
  return usable ? <img className={className} src={item.img} alt={`Cover of ${item.titleLine1}`} loading="lazy" onError={() => setFailed(true)} /> :
    <div className={`coverflowFallback ${className}`} aria-label={`No cover available for ${item.titleLine1}`}><span aria-hidden="true">{item.titleLine1.slice(0, 1) || "B"}</span></div>;
}

export function CoverFlowCarousel({ items, sectionLabel = "BOOKS", autoplay = false, autoplayDelay = 5000, className = "", onCtaClick }: CoverFlowCarouselProps) {
  const [currentIndex, setCurrentIndex] = useState(0);
  const [paused, setPaused] = useState(false);
  const [reducedMotion, setReducedMotion] = useState(false);
  const touchStartX = useRef(0);
  const total = items.length;

  useEffect(() => { setCurrentIndex(0); }, [items]);
  useEffect(() => {
    const media = window.matchMedia("(prefers-reduced-motion: reduce)");
    const update = () => setReducedMotion(media.matches);
    update(); media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, []);

  const nextSlide = useCallback(() => { if (total > 1) setCurrentIndex(prev => (prev + 1) % total); }, [total]);
  const prevSlide = useCallback(() => { if (total > 1) setCurrentIndex(prev => (prev - 1 + total) % total); }, [total]);

  useEffect(() => {
    if (!autoplay || paused || reducedMotion || total <= 1) return;
    const timer = window.setInterval(nextSlide, autoplayDelay);
    return () => window.clearInterval(timer);
  }, [autoplay, autoplayDelay, nextSlide, paused, reducedMotion, total]);

  if (!total) return null;
  const current = items[currentIndex] || items[0];

  return <section className={`coverflow ${className}`} aria-label={sectionLabel} tabIndex={0}
    onMouseEnter={() => setPaused(true)} onMouseLeave={() => setPaused(false)}
    onFocus={() => setPaused(true)} onBlur={event => { if (!event.currentTarget.contains(event.relatedTarget)) setPaused(false); }}
    onKeyDown={event => { if (event.key === "ArrowLeft") { event.preventDefault(); prevSlide(); } else if (event.key === "ArrowRight") { event.preventDefault(); nextSlide(); } }}
    onTouchStart={event => { touchStartX.current = event.touches[0].clientX; }}
    onTouchEnd={event => { const delta = event.changedTouches[0].clientX - touchStartX.current; if (Math.abs(delta) > 45) delta < 0 ? nextSlide() : prevSlide(); }}>
    <div className="coverflowAmbience" aria-hidden="true">{current.img && !current.img.includes("nophoto") && <img src={current.img} alt="" />}</div>
    <div className="coverflowInner">
      {sectionLabel && <div className="coverflowLabel"><span />{sectionLabel}<span /></div>}
      <div className="coverflowStage" aria-live="polite">
        {items.map((item, idx) => {
          const raw = (idx - currentIndex + total) % total;
          const offset = raw <= total / 2 ? raw : raw - total;
          const visible = Math.abs(offset) <= 2;
          const centered = offset === 0;
          return <div key={item.bookId} className={`coverflowSlide ${visible ? `position${offset}` : "positionHidden"} ${centered ? "isCenter" : ""}`} style={{ pointerEvents: visible ? "auto" : "none", zIndex: 30 - Math.abs(offset) * 10 }} aria-hidden={!visible} inert={!visible}>
            <CoverImage key={item.bookId} item={item} className="coverflowImage" />
            <div className="coverflowShade" />
            {centered ? <div className="coverflowContent">
              <span className="coverflowTag">{item.tag || "BOOK"}</span>
              <div className="coverflowCopy">
                <h3>{item.titleLine1}</h3>
                {item.titleLine2 && <p className="coverflowAuthor">{item.titleLine2}</p>}
                <span className="coverflowRule" />
                {item.desc && <p className="coverflowDesc">{item.desc}</p>}
                {item.rating != null && item.rating > 0 && <p className="coverflowRating" aria-label={`Rated ${item.rating.toFixed(2)} out of 5`}>★ {item.rating.toFixed(2)}</p>}
                <button className="coverflowCta" type="button" onClick={() => onCtaClick(item)}>{item.ctaText || "View book"}<ArrowRightIcon /></button>
              </div>
            </div> : <button className="coverflowSideAction" type="button" aria-label={`Show ${item.titleLine1}`} onClick={() => setCurrentIndex(idx)} />}
          </div>;
        })}
      </div>
      {total > 1 && <><button className="coverflowArrow coverflowArrowLeft" type="button" onClick={prevSlide} aria-label="Previous book"><ChevronLeftIcon /></button><button className="coverflowArrow coverflowArrowRight" type="button" onClick={nextSlide} aria-label="Next book"><ChevronRightIcon /></button></>}
      <div className="coverflowDots" aria-label="Choose a book">{items.map((item, idx) => <button key={item.bookId} type="button" className={idx === currentIndex ? "active" : ""} onClick={() => setCurrentIndex(idx)} aria-label={`Show book ${idx + 1}: ${item.titleLine1}`} aria-current={idx === currentIndex ? "true" : undefined} />)}</div>
      <p className="coverflowPosition">{currentIndex + 1} / {total}</p>
    </div>
  </section>;
}

export default CoverFlowCarousel;
