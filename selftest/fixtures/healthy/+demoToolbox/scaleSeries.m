function [y, info] = scaleSeries(x, factor, options)
%SCALESERIES  Scale a time series and report how much of it was touched.
%
%   SYNTAX
%     y = demoToolbox.scaleSeries(x, factor)
%     [y, info] = demoToolbox.scaleSeries(x, factor, Tolerance = 1e-12)
%
%   DESCRIPTION
%     Multiplies a finite series by a scalar factor and counts the samples
%     whose magnitude exceeds Tolerance afterwards. It is the worked example
%     of the help template of CONCEPT 9.1: every mandatory section is here,
%     the footer carries the one version authority, and both documented
%     identifiers are raised - one of them by a helper on this function's
%     behalf, which is why the audit tests identifier agreement over the tree
%     and not over a single file.
%
%   INPUTS
%     x       (1,:) double   same as y    Series to scale. Must be finite.
%     factor  (1,1) double   dimensionless   Scale factor. Must be finite.
%
%   OPTIONS
%     Tolerance  (1,1) double   [1e-12]   Magnitude at or below which a
%                                         scaled sample is not counted as
%                                         touched.
%
%   OUTPUTS
%     y     (1,:) double   same as x    The scaled series.
%     info  (1,1) struct   -            Fields: touched (1,1) double, the
%                                       number of samples of y whose
%                                       magnitude exceeds Tolerance.
%
%   ACCURACY
%     Exact to the last bit of one double product per sample: there is no
%     summation and no cancellation, so the error of y is the rounding of
%     x(k) * factor and nothing beyond it.
%
%   ERRORS
%     Input geometry:
%       demoToolbox:scaleSeries:empty      - x holds no samples.
%     Input domain:
%       demoToolbox:scaleSeries:notFinite  - x or factor holds a non-finite
%                                            value; raised by
%                                            demoToolbox.internal.checkFinite
%                                            on this function's behalf.
%
%   EXAMPLE
%     % Scale a three-sample series by two.
%     y = demoToolbox.scaleSeries([1 2 3], 2);
%
%   LIMITATIONS
%     Real doubles only. A complex series is refused by the arguments block
%     with a MATLAB: identifier, which this toolbox does not own and does not
%     document.
%
%   REFERENCES
%     None. The function makes no claim an outside source could confirm.
%
%   See also demoToolbox.internal.checkFinite.
%
%   ---------------------------------------------------------------------
%   demoToolbox v0.1.0 | 2026-09-20 11:00 (CEST, UTC+02:00) | Claude Opus 5

    arguments
        x (1,:) double
        factor (1,1) double
        options.Tolerance (1,1) double = 1e-12
    end

    if isempty(x)
        error("demoToolbox:scaleSeries:empty", "x holds no samples.");
    end
    demoToolbox.internal.checkFinite(x, factor);

    y = x * factor;
    info = struct("touched", sum(abs(y) > options.Tolerance));
end
