function checkFinite(x, factor)
%CHECKFINITE  Refuse a non-finite series or factor on the caller's behalf.
%
%   SYNTAX
%     demoToolbox.internal.checkFinite(x, factor)
%
%   DESCRIPTION
%     Raises the caller's identifier when either argument is non-finite. The
%     check lives here because more than one public function will need it,
%     and the identifier stays the caller's because that is what a user sees
%     and catches.
%
%   INPUTS
%     x       (1,:) double   same as the caller's   Series to check.
%     factor  (1,1) double   dimensionless          Scale factor to check.
%
%   OUTPUTS
%     (none)
%
%   ACCURACY
%     Not applicable: the function computes no number, it only refuses.
%
%   ERRORS
%     None of its own. It raises the identifier documented by the public
%     function that calls it, which the audit resolves over the whole tree.
%
%   EXAMPLE
%     % Passes silently on finite input.
%     demoToolbox.internal.checkFinite([1 2 3], 2);
%
%   LIMITATIONS
%     Says nothing about which of the two arguments was at fault beyond the
%     message text.
%
%   REFERENCES
%     None.
%
%   See also demoToolbox.scaleSeries.
%
%   ---------------------------------------------------------------------
%   demoToolbox v0.1.0 | 2026-09-20 11:00 (CEST, UTC+02:00) | Claude Opus 5

    arguments
        x (1,:) double
        factor (1,1) double
    end

    if ~all(isfinite(x)) || ~isfinite(factor)
        error("demoToolbox:scaleSeries:notFinite", ...
            "x and factor must be finite.");
    end
end
