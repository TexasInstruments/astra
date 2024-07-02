/**
# This file is taken from MCPI Test Framework and used in CCS testing.
# This script provides functions to initialize Py4J gateway and to access DSS
# data structures.
#
# Script Name    : StartPythonGateway.java
# Version        : 1.00.00
#
# ***********************************************************************************
# * (C) Copyright 2019, Texas Instruments Incorporated. - www.ti.com
# ***********************************************************************************
# *
# *  Redistribution and use in source and binary forms, with or without modification,
# *  are permitted provided that the following conditions are met:
# *
# *    Redistributions of source code must retain the above copyright notice,
# *    this list of conditions and the following disclaimer.
# *
# *    Redistributions in binary form must reproduce the above copyright notice,
# *    this list of conditions and the following disclaimer in the documentation
# *    and/or other materials provided with the distribution.
# *
# *    Neither the name of Texas Instruments Incorporated nor the names of its
# *    contributors may be used to endorse or promote products derived from this
# *    software without specific prior written permission.
# *
# *  THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
# *  AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO,
# *  THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR
# *  PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT  OWNER OR CONTRIBUTORS
# *  BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR
# *  CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF
# *  SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS
# *  INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN
# *  CONTRACT,  STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE)
# *  ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE
# *  POSSIBILITY OF SUCH DAMAGE.
# ======================================================================
# User Modification History
#  Date             Name                Description
# ============    ================     ==================
#  28/11/2015      Kartik Detroja       Initial Version.
#  24/12/2015      Kartik Detroja       Added header and comments in file.
#  04/01/2016      Kartik Detroja       Added API to get Py4J gateway server
#                                       status.
#  07/06/2016      Kartik Detroja       Added support of starting Gateway on
#                                       specified port number.
# ======================================================================
**/

import py4j.GatewayServer;
import com.ti.debug.engine.scripting.*;
import com.ti.ccstudio.scripting.environment.*;

public class StartPythonGateway {

    public StartPythonGateway() {
    }

    // Variable to store DSS debug session object.
	private DebugSession ds = null;
    private static int status = 1;  // Status of Py4J Gateway.
                                    // 1 => Not running, 0 => running.
    private static int port_no = 25333;  // Py4J Gateway Default Port Number.

	public void setCurrentSession( DebugSession newDs ) {
        // Get Debug session object.
		ds = newDs;
	}

	public Breakpoint getBreakpoint() {
        // Return Debug session breakpoint object.
        return ds.breakpoint;
    }

    public Expression getExpression() {
        // Return Debug session Expression object.
        return ds.expression;
    }

	public Memory getMemory() {
        // Return Debug session Memory object.
        return ds.memory;
    }

	public Symbol getSymbol() {
        // Return Debug session Symbol object.
        return ds.symbol;
    }

    public Target getTarget() {
        // Return Debug session Target object.
        return ds.target;
    }

    public SourceStep getSourceStep() {
        // Return Debug session Source Step object.
        return ds.target.sourceStep;
    }

	public ProfileClock getProfileClock() {
        // Return Debug session Source Step object.
        return ds.clock;
    }

    public int getPythonGatewayStatus() {
        // Return status of Py4J Gateway server.
        return status;
    }

    public static void main(String[] args) {
        // Create Py4J Gateway server object and Start gateway server.
        System.out.println("Starting Py4J Gateway Server");
        port_no = Integer.parseInt(args[0]);
        GatewayServer gatewayServer = new GatewayServer(new StartPythonGateway(), port_no);
        gatewayServer.start();
        status = 0;
    }

}
