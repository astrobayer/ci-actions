classdef TestScaleSeries < matlab.unittest.TestCase
%TESTSCALESERIES  Contract and metamorphic tests of demoToolbox.scaleSeries.
%
%   DESCRIPTION
%     The fixture suite of the ci-actions self-tests. It is never executed
%     here - this repository has no MATLAB - and exists so the audit has a
%     classdef file with the test profile's sections to read.
%
%   COVERAGE
%     contract     - both documented identifiers fire.
%     metamorphic  - scaling twice equals scaling by the product.
%
%   ---------------------------------------------------------------------
%   demoToolbox v0.1.0 | 2026-09-20 11:00 (CEST, UTC+02:00) | Claude Opus 5

    methods (Test, TestTags = {'contract'})
        function emptyInputRefused(testCase)
            testCase.verifyError(@() demoToolbox.scaleSeries([], 2), ...
                "demoToolbox:scaleSeries:empty");
        end

        function nonFiniteRefused(testCase)
            testCase.verifyError(@() demoToolbox.scaleSeries([1 Inf], 2), ...
                "demoToolbox:scaleSeries:notFinite");
        end
    end

    methods (Test, TestTags = {'metamorphic'})
        function scalingComposes(testCase)
            x = [1 2 3];
            testCase.verifyEqual( ...
                demoToolbox.scaleSeries(demoToolbox.scaleSeries(x, 2), 3), ...
                demoToolbox.scaleSeries(x, 6));
        end
    end
end
