// Modifications Copyright (C) 2026 Robbo. See NOTICE at repository root.

/** Ensure that a function is only run once every `wait` milliseconds */
// eslint-disable-next-line max-classes-per-file
function throttle(fn, wait) {
    let time = 0;
    function delay() {
    // Do not call the function until at least `wait` seconds after the
    // last time the function was called.
        const now = Date.now();
        if (time + wait < now) {
            time = now;
            fn();
        }
    }
    return delay;
}

export class ElementViewing {
    /**
   * A wrapper for an HTMLElement that tracks whether the element has been
   * viewed or not.
   */
    constructor(el, viewedAfterMs, callback) {
        this.el = el;
        this.viewedAfterMs = viewedAfterMs;
        this.callback = callback;

        this.topSeen = false;
        this.bottomSeen = false;
        this.seenForMs = 0;
        this.becameVisibleAt = undefined;
        this.checkTimer = undefined;
        this.hasBeenViewed = false;
    }

    getBoundingRect() {
        return this.el.getBoundingClientRect();
    }

    /** This element has become visible on screen.
   *
   * (may be called even when already on screen though)
   */
    handleVisible() {
        if (!this.hasBeenViewed && this.becameVisibleAt === undefined) {
            this.becameVisibleAt = Date.now();
            this.scheduleCheck(this.viewedAfterMs - this.seenForMs);
        }
    }

    scheduleCheck(delay) {
        this.checkTimer = setTimeout(() => {
            this.checkTimer = undefined;
            // Read the remainder first: the clock can cross the threshold during this callback.
            const remaining = this.viewedAfterMs - this.getTotalTimeSeen();
            this.checkIfViewed();
            if (!this.hasBeenViewed && this.becameVisibleAt !== undefined && remaining > 0) {
                this.scheduleCheck(remaining);
            }
        }, Math.max(0, delay));
    }

    handleNotVisible() {
        if (this.becameVisibleAt !== undefined) {
            clearTimeout(this.checkTimer);
            this.checkTimer = undefined;
            this.seenForMs += Date.now() - this.becameVisibleAt;
            this.becameVisibleAt = undefined;
            this.checkIfViewed();
        }
    }

    markTopSeen() {
    // If this element has been seen for enough time, but the top wasn't visible, it may now be
    // considered viewed.
        this.topSeen = true;
        this.checkIfViewed();
    }

    markBottomSeen() {
        this.bottomSeen = true;
        this.checkIfViewed();
    }

    getTotalTimeSeen() {
        if (this.becameVisibleAt !== undefined) {
            return this.seenForMs + (Date.now() - this.becameVisibleAt);
        }
        return this.seenForMs;
    }

    areViewedCriteriaMet() {
        return this.topSeen && this.bottomSeen && (this.getTotalTimeSeen() >= this.viewedAfterMs);
    }

    checkIfViewed() {
    // User can provide a "now" value for testing purposes.
        if (this.hasBeenViewed) {
            return;
        }
        if (this.areViewedCriteriaMet()) {
            clearTimeout(this.checkTimer);
            this.checkTimer = undefined;
            this.hasBeenViewed = true;
            // Report to the tracker that we have been viewed
            this.callback(this.el, { elementHasBeenViewed: this.hasBeenViewed });
        }
    }
}

export class ViewedEventTracker {
    /**
   * When the top or bottom of an element is first viewed, and the entire
   * element is viewed for a specified amount of time, the callback is called,
   * passing the element that was viewed, and an event object having the
   * following field:
   *
   * *   hasBeenViewed (bool): true if all the conditions for being
   *     considered "viewed" have been met.
   */
    constructor() {
        this.elementViewings = new Set();
        this.handlers = [];
        if (window === window.parent) {
          // Preview (legacy LMS frontend).
          this.registerDomHandlers();
        } else {
          // Learning MFE.
          window.addEventListener('message', this.handleVisibilityMessage.bind(this));
        }
    }

    /** Add an element to track.  */
    addElement(element, viewedAfterMs) {
        this.elementViewings.add(
            new ElementViewing(
                element,
                viewedAfterMs,
                (el, event) => this.callHandlers(el, event),
            ),
        );
        // Update visibility status immediately after adding the element (in case it's already visible).
        // We don't need this for the Learning MFE because it will send a message once the iframe is loaded.
        if (window === window.parent) {
          this.updateVisible();
        }
    }

    /** Register a new handler to be called when an element has been viewed.  */
    addHandler(handler) {
        this.handlers.push(handler);
    }

    /** Mark which elements are currently visible.
   *
   *  Also marks when an elements top or bottom has been seen.
   * */
    updateVisible(topPosition = 0, viewportHeight = window.innerHeight) {
        this.elementViewings.forEach((elv) => {
            if (elv.hasBeenViewed) {
                return;
            }

            const rect = elv.getBoundingRect();
            const top = rect.top + topPosition;
            const bottom = rect.bottom + topPosition;
            if (bottom <= top || bottom <= 0 || top >= viewportHeight) {
                elv.handleNotVisible();
                return;
            }

            // A tall block can fill the viewport with neither edge currently on screen.
            elv.handleVisible();
            if (top >= 0) {
                elv.markTopSeen();
            }
            if (bottom <= viewportHeight) {
                elv.markBottomSeen();
            }
        });
    }

    registerDomHandlers() {
        window.onscroll = throttle(() => this.updateVisible(), 100);
        window.onresize = throttle(() => this.updateVisible(), 100);
        this.updateVisible();
    }

    /** Call the handlers for all newly-viewed elements and pause tracking
   *  for recently disappeared elements.
   */
    callHandlers(el, event) {
        this.handlers.forEach((handler) => {
            handler(el, event);
        });
    }

    /** Handle a unit.visibilityStatus message from the Learning MFE. */
    handleVisibilityMessage(event) {
        if (event.source !== window.parent || !event.data || event.data.type !== 'unit.visibilityStatus') {
            return;
        }
        const { topPosition, viewportHeight } = event.data.data || {};
        if (Number.isFinite(topPosition) && Number.isFinite(viewportHeight) && viewportHeight > 0) {
            this.updateVisible(topPosition, viewportHeight);
        }
    }
}
